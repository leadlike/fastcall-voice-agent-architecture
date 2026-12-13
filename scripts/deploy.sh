#!/usr/bin/env bash
# Deploy the whole stack to your Asterisk server from your workstation.
# Reads .env (see .env.example), renders the placeholders, installs configs + pipeline, reloads Asterisk.
#   scripts/deploy.sh
set -euo pipefail
cd "$(dirname "$0")/.."
. "$(dirname "$0")/load-env.sh"   # literal KEY=VALUE reader: .env is data, never executed
load_env ./.env
SSH_KEY="${SSH_KEY/#\~/$HOME}"   # the loader does not expand ~
: "${SERVER_IP:?}" "${SSH_KEY:?}" "${PHONE_E164:?}" "${CALLER_NAME:?}" "${ELEVENLABS_AGENT_ID:?}" "${ALLOWED_DESTINATIONS:?set the E.164 allow-list in .env}"
for v in SERVER_IP SSH_USER SSH_KEY PHONE_E164 CALLER_NAME ELEVENLABS_AGENT_ID ELEVENLABS_API_KEY GEMINI_API_KEY AGENT_REQUIRED_SNIPPETS ALLOWED_DESTINATIONS; do
  [[ "${!v:-}" != *[[:cntrl:]]* ]] || { echo "Refused: control character in $v" >&2; exit 1; }
done
[[ "$CALLER_NAME" != *'"'* ]] || { echo "Refused: CALLER_NAME must not contain a double quote" >&2; exit 1; }
esc() { printf %s "$1" | sed -e 's/[\\&|]/\\&/g'; }   # escape sed replacement metacharacters
HOST="${SSH_USER:-ubuntu}@${SERVER_IP}"
build=$(mktemp -d); trap 'rm -rf "$build"' EXIT
cp -r asterisk scripts db agents "$build/"
render() { sed -i.bak -e "s|<YOUR_SERVER_IP>|$(esc "$SERVER_IP")|g" -e "s|<YOUR_PHONE_E164>|$(esc "$PHONE_E164")|g" \
  -e "s|<CALLER_NAME>|$(esc "$CALLER_NAME")|g" -e "s|__PUBLIC_IP__|$(esc "$SERVER_IP")|g" \
  -e "s|__TELNYX_SIP_USER__|$(esc "${TELNYX_SIP_USER:-}")|" -e "s|__TELNYX_SIP_PASSWORD__|$(esc "${TELNYX_SIP_PASSWORD:-}")|" \
  -e "s|__ASTERISK_EL_USER__|$(esc "${ASTERISK_EL_USER:-}")|" -e "s|__ASTERISK_EL_PASSWORD__|$(esc "${ASTERISK_EL_PASSWORD:-}")|" "$1"; rm -f "$1.bak"; }
for f in asterisk/extensions_fastcall.conf asterisk/pjsip_fastcall.conf.template scripts/fastcall-call.sh; do render "$build/$f"; done
mv "$build/asterisk/pjsip_fastcall.conf.template" "$build/asterisk/pjsip_fastcall.conf"
printf "%s\n" "${PROMPT_REASON:-Manual update of agents/agent.prompt.md}" > "$build/.prompt_reason"
tar czf "$build.tgz" -C "$build" .; scp -q -i "$SSH_KEY" "$build.tgz" "$HOST:/tmp/fastcall.tgz"; rm -f "$build.tgz"

# server-side .env (streamed over stdin, never on a command line)
{ for v in ELEVENLABS_AGENT_ID ELEVENLABS_API_KEY GEMINI_API_KEY GEMINI_QA_MODEL GEMINI_IMPROVE_MODEL AGENT_REQUIRED_SNIPPETS ALLOWED_DESTINATIONS \
           RCLONE_REMOTE GDRIVE_DIR DELETE_WAV_AFTER_MP3 CF_ACCOUNT_ID CF_D1_DATABASE_ID CF_API_TOKEN; do
    if [ -n "${!v:-}" ]; then echo "$v=${!v}"; fi; done; } |
  ssh -i "$SSH_KEY" "$HOST" 'sudo mkdir -p /opt/fastcall && sudo tee /opt/fastcall/.env >/dev/null && sudo chown root:asterisk /opt/fastcall/.env && sudo chmod 640 /opt/fastcall/.env'

ssh -i "$SSH_KEY" "$HOST" 'set -e
d=$(mktemp -d); tar xzf /tmp/fastcall.tgz -C "$d"; rm /tmp/fastcall.tgz; cd "$d"
sudo install -o asterisk -g asterisk -m 640 asterisk/pjsip_fastcall.conf /etc/asterisk/pjsip_fastcall.conf
sudo install -o asterisk -g asterisk -m 644 asterisk/extensions_fastcall.conf asterisk/amd.conf /etc/asterisk/
sudo grep -q "^#include pjsip_fastcall.conf" /etc/asterisk/pjsip.conf || echo "#include pjsip_fastcall.conf" | sudo tee -a /etc/asterisk/pjsip.conf >/dev/null
sudo grep -q "^#include extensions_fastcall.conf" /etc/asterisk/extensions.conf || echo "#include extensions_fastcall.conf" | sudo tee -a /etc/asterisk/extensions.conf >/dev/null
sudo mkdir -p /opt/fastcall/bin /opt/fastcall/db /opt/fastcall/agents /opt/fastcall/data/proposals /opt/fastcall/recordings /var/spool/asterisk/monitor
sudo install -m 755 scripts/*.py scripts/post-call.sh scripts/load-env.sh /opt/fastcall/bin/
sudo install -m 755 scripts/fastcall-call.sh /usr/local/bin/fastcall-call
sudo install -m 644 db/schema.sql /opt/fastcall/db/; sudo install -m 644 agents/agent.prompt.md /opt/fastcall/agents/
sudo chown -R asterisk:asterisk /opt/fastcall/data /opt/fastcall/recordings /var/spool/asterisk/monitor
sudo chmod 750 /opt/fastcall/data /opt/fastcall/recordings
REASON=$(cat .prompt_reason); cd /; rm -rf "$d"
sudo -u asterisk /opt/fastcall/bin/init-db.py
sudo -u asterisk /opt/fastcall/bin/improve-prompt.py --register /opt/fastcall/agents/agent.prompt.md --reason "$REASON"
sudo asterisk -rx "module reload res_pjsip.so" >/dev/null; sudo asterisk -rx "dialplan reload"; sudo asterisk -rx "module reload app_amd.so" >/dev/null
sudo asterisk -rx "pjsip show endpoints" | grep -E "Endpoint:"
sudo asterisk -rx "dialplan show 700@fastcall-tests" | head -4'
