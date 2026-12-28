# Finds the Airflow of this server as its own services start it, and runs what reads it.
airflow() {
  local units services at python
  mapfile -t units < <(systemctl list-unit-files --no-legend 'airflow*.service' 2>/dev/null | cut -d' ' -f1)
  services="" at=""
  if ((${#units[@]})); then
    services=$(systemctl show -p ExecStart -p Environment -p EnvironmentFiles "${units[@]}" 2>/dev/null)
  fi
  if [[ $services =~ (/[^[:space:]\;\"\'=]*/bin)/(airflow|activate) ]]; then at=${BASH_REMATCH[1]}/airflow; fi
  for at in "$at" "$HOME"/*/bin/airflow "$(type -P airflow)"; do
    # The first line of the program says which Python it runs with. One that says another
    # program, as a shell, is passed over: it would be given what only a Python takes.
    if [[ -f $at && -r $at ]] && IFS= read -r python < "$at" && [[ $python =~ ^'#!'/.*/python[0-9.]*$ && -x ${python:2} ]]; then
      SERVICES=$services COLUMNS=250 "${python:2}" -I -B -W ignore - "$@" < <(printf '%s' "$reads")
      return
    fi
  done
  echo "no Airflow was found in this server: neither in its services nor in a folder of this user" >&2
  return 127
}
