#!/usr/bin/env bash
# Track B: who can see the skill? Run it once per identity (owner, granted user, user WITHOUT grant).
#
# Prerequisites: Databricks CLI v1.20.0+ with one configuration profile per identity, e.g.
#   databricks auth login --host "$DATABRICKS_HOST" --profile poc_owner
#   databricks auth login --host "$DATABRICKS_HOST" --profile poc_nogrant   # a user or service principal with NO grant on the skill
#
# Usage:
#   ./skill_access_check.sh <profile> <catalog> <schema> <skill_id>
#   ./skill_access_check.sh poc_owner   <catalog> <schema> lakehouse_rt_poc_data_guide   # expect: all OK
#   ./skill_access_check.sh poc_nogrant <catalog> <schema> lakehouse_rt_poc_data_guide   # expect: all DENIED, no content printed
#
# The skill content is never printed: only exit status and the first error line.
set -u
PROFILE="${1:?profile}"; CATALOG="${2:?catalog}"; SCHEMA="${3:?schema}"; SKILL="${4:?skill_id}"
TMP="$(mktemp -d)"; trap 'rm -rf "$TMP"' EXIT

run() {  # label, command...
  local label="$1"; shift
  if out="$("$@" 2>&1)"; then echo "OK      $label"; return 0
  else echo "DENIED  $label  -> $(echo "$out" | head -n1 | cut -c1-160)"; return 1; fi
}

echo "profile=$PROFILE skill=$CATALOG.$SCHEMA.$SKILL"
run "list skills in schema" \
  bash -c "databricks ai-gateway list-skills 'schemas/$CATALOG.$SCHEMA' --profile '$PROFILE' | grep -q '$SKILL'"
run "get skill metadata" \
  databricks ai-gateway get-skill "skills/$CATALOG.$SCHEMA.$SKILL" --profile "$PROFILE"
# Reading the bundle through the Files API is how a consumer downloads it (READ VOLUME).
# confirmar no workspace: the exact download path/permission error for a user without grant.
run "download SKILL.md" \
  databricks fs cp "dbfs:/Skills/$CATALOG/$SCHEMA/$SKILL/SKILL.md" "$TMP/SKILL.md" --profile "$PROFILE"
if [ -s "$TMP/SKILL.md" ]; then echo "content bytes downloaded: $(wc -c < "$TMP/SKILL.md")"; else echo "content bytes downloaded: 0"; fi
