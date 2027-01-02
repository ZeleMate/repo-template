# Embedded in bootstrap-github.sh. Compare only the fields in each requirement.
def path_join($p; $k): if $p == "" then $k else "\($p).\($k)" end;
def show: if type == "string" then . else tojson end;
def covers($w):
  if ($w | type) == "object" then
    type == "object" and (. as $g | all($w | to_entries[]; . as $e | $g | has($e.key) and (.[$e.key] | covers($e.value))))
  elif ($w | type) == "array" then
    type == "array" and (if ($w | length) == 0 then length == 0 else . as $g | all($w[]; . as $x | any($g[]; covers($x))) end)
  else . == $w end;
def misses($w; $p):
  if ($w | type) == "object" then
    if type != "object" then "unknown\t\($p): not in GitHub's answer"
    else . as $g | $w | to_entries[] | . as $e
      | if ($g | has($e.key)) then ($g[$e.key] | misses($e.value; path_join($p; $e.key)))
        else "unknown\t\(path_join($p; $e.key)): not in GitHub's answer" end
    end
  elif ($w | type) == "array" then
    if type != "array" then "drift\t\($p) = \(show) (want \($w | show))"
    elif ($w | length) == 0 then
      if length == 0 then empty else "drift\t\($p) = \(show) (want [])" end
    else . as $g | $w[] | . as $x | select(any($g[]; covers($x)) | not) | "drift\t\($p) lacks \($x | show)" end
  elif . == $w then empty
  else "drift\t\($p) = \(show) (want \($w | show))" end;

# One verdict for a matching field, or a verdict per difference below it.
def verdicts($w):
  if ($w | length) == 0 then "ok\t"
  elif type != "object" then "unknown\tGitHub's answer has no fields"
  else . as $g | $w | to_entries[] | . as $e | [$g | misses({($e.key): $e.value}; "")]
    | if length > 0 then .[]
      else "ok\t\($e.key)" + ($g[$e.key] | if type == "object" or type == "array" then "" else " = \(tostring)" end) end
  end;

# GitHub returns either an array or a named array with a count. Only a readable
# collection can establish that an item is absent. Never guess which id to update.
def contains_keys($key): . as $item | all($key | keys[]; . as $k | $item | has($k));
def item_id($key):
  (if type == "array" then .
   elif type == "object" then [.[] | arrays]
     | if length == 1 then .[0] else error("expected one collection") end
   else error("not a collection") end)
  | if any(.[]; type != "object" or (.id | type) != "number" or (contains_keys($key) | not))
    then error("missing id or key") else . end
  | map(select(covers($key)))
  | if length > 1 then error("ambiguous key") else .[0].id // "" end;

def nonempty_string: type == "string" and length > 0;
def optional($key; valid): if has($key) then .[$key] | valid else true end;
def valid_setting:
  (.name | nonempty_string) and
  optional("unavailable"; nonempty_string) and
  (if has("endpoint") then
     (.endpoint | nonempty_string) and
     optional("method"; . == "POST" or . == "PUT" or . == "PATCH") and
     optional("body"; type == "object") and optional("body_file"; nonempty_string) and
     (has("body") and has("body_file") | not) and
     optional("expect"; type == "object") and
     optional("when"; type == "object" and length > 0 and all(.[]; type == "object")) and
     optional("key"; type == "object" and length > 0) and
     ((has("key") | not) or has("body") or has("body_file"))
   else (keys - ["name", "unavailable"] | length == 0) end);

# Slurp so an empty file or two concatenated JSON documents cannot pass.
def settings($repo):
  if length != 1 or (.[0].settings | type != "array" or length == 0)
  then error("expected a non-empty settings array") else .[0].settings[] end
  | if valid_setting then . else error("invalid setting: \(.name)") end
  | if .endpoint then .endpoint |= sub("[{]repo[}]"; $repo) else . end;
