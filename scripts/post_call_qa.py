#!/usr/bin/env python3
"""Transcribe + QA one FastCall recording with Gemini, store it in SQLite.
  post_call_qa.py --mp3 FILE --callee +972... --task "..." --amd HUMAN --intro custom/intro_pro
  post_call_qa.py --reprocess        # retry every call whose QA failed (qa_score IS NULL)"""
import argparse, base64, json, os, subprocess, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fastcall_common as fc

INTROS = {  # texts of the Asterisk recordings, so QA knows what was already said before the AI joined
    "custom/intro_pro": "שלום, מדבר ג'ון דו, אשמח לקבוע פגישה.",
    "custom/intro_tor": "שלום, מדבר ג'ון דו, אני מעוניין לקבוע תור בבקשה.",
    "custom/intro_casual": "היי, מה קורה? מדבר ג'ון, רציתי לקבוע איתך פגישה.",
    "custom/intro_casual_m": "היי, מה קורה? מדבר ג'ון, רציתי לקבוע אִתְּךָ (itcha, masculin) פגישה.",
    "custom/intro_casual_f": "היי, מה קורה? מדבר ג'ון, רציתי לקבוע אִתָּךְ (itach, féminin) פגישה.",
    "custom/intro_neutral": "היי, מה קורה? מדבר ג'ון.",
    "custom/intro_short": "היי, מה קורה? זה ג'ון, יש לך רגע?",
}
VOICEMAIL = "שלום, מדבר ג'ון דו. התקשרתי כדי לקבוע פגישה, אשמח שתחזרו אליי למספר הזה. תודה ויום טוב."

SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "transcript": {"type": "ARRAY", "items": {"type": "OBJECT", "properties": {
            "t": {"type": "STRING", "description": "mm:ss from the start of the recording"},
            "speaker": {"type": "STRING", "enum": ["Agent", "Client"]},
            "text": {"type": "STRING", "description": "verbatim, original language (Hebrew/French/English)"}},
            "required": ["t", "speaker", "text"]}},
        "qa_score": {"type": "INTEGER", "description": "0-100"},
        "qa_issues": {"type": "ARRAY", "items": {"type": "OBJECT", "properties": {
            "category": {"type": "STRING", "enum": ["re_introduction", "latency", "misunderstanding",
                         "amd_routing", "gender_agreement", "tone_mismatch", "language", "accent_mention", "hallucination", "task_failure",
                         "politeness", "audio_quality", "other"]},
            "severity": {"type": "STRING", "enum": ["low", "medium", "high"]},
            "t": {"type": "STRING"},
            "detail": {"type": "STRING", "description": "in French"}},
            "required": ["category", "severity", "detail"]}},
        "outcome": {"type": "STRING", "description": "one sentence in French: what was obtained"},
    },
    "required": ["transcript", "qa_score", "qa_issues", "outcome"],
}

QA_PROMPT = """Tu es l'auditeur qualité de FastCall, un service d'appels téléphoniques (confirmations et demandes, jamais de vente).
L'enregistrement contient tout l'appel, les deux côtés mélangés.
- [Agent] = côté John Doe : d'abord une intro audio pré-enregistrée jouée par Asterisk, puis l'agent IA vocal (voix de John, accent français).
- [Client] = la personne ou l'organisme appelé (ou un répondeur).
Contexte de l'appel :
- Tâche : {task}
- Détection répondeur Asterisk (AMD) : {amd}
- Intro jouée avant que l'IA ne parle : {intro}
- Genre de l'interlocuteur transmis à l'agent : {gender} (M = homme, F = femme, U = inconnu)
- Contexte tonal demandé (CALL_CONTEXT) : {context}
  business = jovial, dynamique, assuré, hébreu professionnel chaleureux ; personal = jovial, familier, slang léger (אחי, סבבה, מעולה),
  phrases courtes ; medical = lent, posé, un peu fatigué si douleur/maladie, phrases courtes avec pauses ;
  care_insurance = lent, très distinct, patient, chiffres et dates articulés ; appointment = neutre, calme, poli, efficace.
- Message répondeur possible : {voicemail}

Produis :
1. transcript : transcription complète horodatée, tour par tour, dans la langue d'origine (hébreu/français/anglais), sans traduire.
2. qa_score sur 100 (100 = appel parfait, tâche accomplie, naturel).
3. qa_issues : chaque problème avec catégorie, gravité, horodatage, détail en français. À vérifier notamment :
   - re_introduction : l'IA se re-présente ou répète le bonjour alors que l'intro audio l'a déjà fait ;
   - latency : silences longs avant les réponses de l'agent, interlocuteur qui dit "הלו?" faute de réponse ;
   - misunderstanding : expression hébraïque/française mal comprise, réponse à côté ;
   - gender_agreement (pénalité forte, −15 points minimum par erreur) : toute faute d'accord masculin/féminin en hébreu
     dans les phrases de l'agent adressées à l'interlocuteur (אתה/את, יכול/יכולה, לך lecha/lach, איתך itcha/itach,
     שלך shelcha/shelach, impératifs et futurs תוכל/תוכלי…), y compris dans l'intro audio. Si le genre transmis est U,
     toute forme genrée à la 2e personne utilisée avant que le genre soit établi sans ambiguïté par l'interlocuteur
     (terminaisons "מדברת"/"מדבר", prénom, voix) est une erreur. Un changement de genre en cours d'appel sans raison aussi.
     Indique dans le détail la forme fautive et la forme correcte. Les accords de l'agent sur lui-même sont au masculin.
   - tone_mismatch : ton, débit (lent vs dynamique) ou registre (familier vs formel/calme) de l'agent non alignés avec le
     contexte demandé (ex. débit rapide en medical/care_insurance, slang en business/appointment/medical, ton froid en personal,
     numéros de dossier dits trop vite). Juge à l'écoute de l'audio, pas seulement le texte.
   - amd_routing : humain traité comme répondeur ou inversement, intro jouée sur un répondeur, message laissé à un humain ;
   - accent_mention : l'agent parle de son accent ou s'en excuse sans qu'on le lui demande ;
   - hallucination : informations inventées (dates, numéros, données personnelles) ;
   - task_failure : tâche non accomplie alors qu'elle était possible ; détails non confirmés à voix haute.
4. outcome : une phrase en français sur le résultat.
Liste vide si aucun problème. Ne mets aucun texte hors du JSON."""


def duration(path):
    try:
        out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                              "-of", "default=nw=1:nk=1", path], capture_output=True, text=True, check=True)
        return round(float(out.stdout.strip()), 1)
    except Exception:
        return None


def analyse(mp3, task, amd, intro, gender="U", context="appointment"):
    audio = base64.b64encode(open(mp3, "rb").read()).decode()
    text = QA_PROMPT.format(task=task or "(aucune)", amd=amd or "SKIPPED",
                            intro=INTROS.get(intro, intro or "(aucune)"), voicemail=VOICEMAIL,
                            gender=gender or "U", context=context or "appointment")
    model = os.environ.get("GEMINI_QA_MODEL", "gemini-3.5-flash-lite")
    res = fc.gemini(model, [{"text": text}, {"inline_data": {"mime_type": "audio/mp3", "data": audio}}], SCHEMA)
    transcript = "\n".join(f"[{l.get('t','')}] [{l['speaker']}] {l['text']}" for l in res.get("transcript", []))
    issues = res.get("qa_issues", [])
    if res.get("outcome"):
        issues = issues + [{"category": "outcome", "severity": "info", "detail": res["outcome"]}]
    score = max(0, min(100, int(res.get("qa_score", 0))))
    return transcript, score, issues


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mp3"); ap.add_argument("--callee", default=""); ap.add_argument("--task", default="")
    ap.add_argument("--amd", default="SKIPPED"); ap.add_argument("--intro", default="")
    ap.add_argument("--gender", default="U", choices=["M", "F", "U"])
    ap.add_argument("--context", default="appointment", choices=["appointment", "business", "personal", "medical", "care_insurance"])
    ap.add_argument("--reprocess", action="store_true", help="retry calls whose QA is missing")
    a = ap.parse_args()
    fc.load_env()
    con = fc.db()

    if a.reprocess:
        rows = con.execute("SELECT id, audio_path, task, amd_status, gender, call_context FROM calls WHERE qa_score IS NULL").fetchall()
        for r in rows:
            try:
                t, s, i = analyse(r["audio_path"], r["task"], r["amd_status"], "", r["gender"] or "U", r["call_context"] or "appointment")
                con.execute("UPDATE calls SET transcript=?, qa_score=?, qa_issues=? WHERE id=?",
                            (t, s, json.dumps(i, ensure_ascii=False), r["id"])); con.commit()
                print(f"call {r['id']}: score {s}")
            except Exception as e:
                print(f"call {r['id']}: still failing: {e}")
        return

    version, _ = fc.active_version(con)
    con.execute("""INSERT OR IGNORE INTO calls(callee, task, amd_status, duration_sec, audio_path, prompt_version, gender, call_context)
                   VALUES(?,?,?,?,?,?,?,?)""", (a.callee, a.task, a.amd, duration(a.mp3), a.mp3, version, a.gender, a.context))
    con.commit()
    call_id = con.execute("SELECT id FROM calls WHERE audio_path=?", (a.mp3,)).fetchone()["id"]
    try:
        transcript, score, issues = analyse(a.mp3, a.task, a.amd, a.intro, a.gender, a.context)
    except Exception as e:  # row stays with qa_score NULL -> picked up by --reprocess
        con.execute("UPDATE calls SET qa_issues=? WHERE id=?",
                    (json.dumps([{"category": "pipeline", "severity": "high", "detail": str(e)[:400]}]), call_id))
        con.commit()
        print(f"call {call_id}: QA failed: {e}"); sys.exit(1)
    con.execute("UPDATE calls SET transcript=?, qa_score=?, qa_issues=? WHERE id=?",
                (transcript, score, json.dumps(issues, ensure_ascii=False), call_id))
    con.commit()
    print(f"call {call_id}: score {score}, {len(issues)} issue(s), prompt {version}")


if __name__ == "__main__":
    main()
