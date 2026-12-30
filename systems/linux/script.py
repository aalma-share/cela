"""Writes what the shell of the server is given, from what passed the check.

Every word goes between single quotes, so the shell there finds in them nothing to put
in its place, to run or to write. Only three things are left out of the quotes, and all
of them are written here: the home folder, the * and the ? of a path, and what joins one
command to another.

What it brings is cut there, and not here, so that a long answer does not go on being
read. How each command ended is told apart from what the commands say by a word that is
new each time.
"""

import re
from pathlib import Path as File

from systems.linux import secret_names
from systems.linux.check import Command, Path, Pipeline
from systems.linux.line import Word

_HERE = File(__file__).parent / "on_the_server"
_AIRFLOW = "airflow "
# What Cela adds to Airflow's own command line.
OWN = {
    "airflow dags overview": "overview",
    "airflow dags why": "why",
    "airflow tasks log": "log",
}


def quoted(text: str) -> str:
    """Returns a text as one word in which the shell finds nothing to do."""
    return "'" + text.replace("'", "'\\''") + "'"


def _path(path: Path) -> str:
    """Returns a path as the shell there reads it."""
    start, rest = "", path.text
    if not rest:
        return quoted(rest)
    if _HOME.match(rest):
        start, rest = '"$HOME"', rest.after(1)
    elif not path.as_it_is and not re.match(r"/|\.\.?(/|$)", rest):
        # One that begins with a dash would be an option.
        start = "./"
    return start + "".join(
        piece if is_sign else quoted(piece) for piece, is_sign in rest.pieces() if piece
    )


_HOME = re.compile(r"~(/|$)")


def _word(word: str | Path) -> str:
    if isinstance(word, Path):
        return _path(word)
    if isinstance(word, Word) and 0 in word.bare and _HOME.match(word):
        return '"$HOME"' + (quoted(word[1:]) if word[1:] else "")
    return quoted(word)


# top and rpm make a file or a folder of their own in the home folder, if they find it.
# ps and top cut each line at what COLUMNS says, also before a grep, and with no sign of
# it. 512 is the most that top takes. jq shows its environment, so it is given none.
_BEFORE = {
    "ps": "COLUMNS=100000",
    "top": "COLUMNS=512 XDG_CONFIG_HOME=/dev/null",
    "rpm": "HOME=/dev/null",
    "jq": 'env -i PATH="$PATH" LC_ALL="$LC_ALL"',
}


def _command(command: Command) -> str:
    words = map(_word, [*command.options, *command.added, *command.operands])
    if command.name.startswith(_AIRFLOW):
        own = OWN.get(command.name)
        name = ["airflow", own or "cli"]
        name += [] if own else command.name.split()[1:]
    else:
        name = command.name.split()
        name[:0] = [_BEFORE[name[0]]] if name[0] in _BEFORE else []
    return " ".join([*name, *words, *([command.errors] if command.errors else [])])


def script(pipelines: list[Pipeline], token: str, most: int) -> bytes:
    """Returns what bash is given by its standard input.

    Args:
        pipelines: what passed the check.
        token: the word that begins each line in which the script says something of its
            own, among those of the errors.
        most: how many bytes it may bring.
    """
    lines = [
        f"token={quoted(token)}",
        f"secret={quoted('|'.join(secret_names.NAMES))}",
        "printf '%s\\n' \"$token began\"; printf '%s\\n' \"$token began\" >&2",
        _SEE,
    ]
    names = [command.name for x in pipelines for command in x.commands]
    if any(name.startswith(_AIRFLOW) for name in names):
        lines.append(airflow())
    # The whole is read before any of it runs, so no command reads it as its input.
    lines += ["{", "ended=0"]
    for number, pipeline in enumerate(pipelines):
        lines += _pipeline(number, pipeline)
    # With no wait to fill a block, what there is comes also if it has to be stopped.
    lines.append(f"}} </dev/null | stdbuf -o0 head -c {most}")
    lines.append("printf '%s\\n' \"$token all\" >&2")
    return ("\n".join(lines) + "\n").encode("utf-8", "surrogatepass")


def sent(pipelines: list[Pipeline]) -> str:
    """Returns the commands as the server is given them, for the activity.

    What goes with them is the same each time, so it is only named.
    """
    names = [command.name for x in pipelines for command in x.commands]
    said = ["# Before it, Cela's own lines: they stop it if a file may hold a secret"]
    if any(name.startswith(_AIRFLOW) for name in names):
        said.append(
            "# airflow is here a program of Cela's own, sent with it. It only reads"
        )
    line = ""
    for pipeline in pipelines:
        line += f"{' ' * (pipeline.after != ';')}{pipeline.after} " if line else ""
        line += _runs(pipeline)
    return "\n".join([*said, line])


def _runs(pipeline: Pipeline) -> str:
    return " | ".join(map(_command, pipeline.commands))


def _pipeline(number: int, pipeline: Pipeline) -> list[str]:
    """Returns the lines that run some commands joined by pipes, and say how it went."""
    paths = " ".join(_path(x) for c in pipeline.commands for x in c.paths())
    files = [_path(x) for c in pipeline.commands if c.name == "diff" for x in c.paths()]
    lines = [
        *([f"see {paths}"] if paths else []),
        *([f"not_folders {' '.join(files)}"] if files else []),
        _runs(pipeline),
        'how=("${PIPESTATUS[@]}"); ended=${how[-1]}; '
        f"printf '%s\\n' \"$token ended {number} ${{how[*]}}\" >&2",
    ]
    if pipeline.after == ";":
        return lines
    sign = "==" if pipeline.after == "&&" else "!="
    return [f"if [[ $ended {sign} 0 ]]; then", *lines, "fi"]


# Looks at the name that each file really has, once its * are read and its links are
# followed, and ends everything if it is one that is not read.
_SEE = r"""
no() { printf '%s\n' "$token no $1 $2" >&2; exit; }
see() {
  local given real part IFS=/
  for given; do
    # If it is not there, the command itself says so.
    [[ -e $given ]] || continue
    # A pipe that a process has, or a file that is gone, is nowhere by its real name.
    real=$(readlink -f -- "$given")
    if [[ ! -f $real && ! -d $real && $real != /dev/null ]]; then no kind "$given"; fi
    set -f
    for part in ${real,,}; do
      if [[ $part == @($secret) ]]; then no secret "$given"; fi
    done
    set +f
  done
}
# Of two folders, diff compares the files that are in both.
not_folders() {
  local given
  for given; do
    if [[ -d $given ]]; then no folder "$given"; fi
  done
}
shopt -s extglob
"""


def airflow() -> str:
    """Returns the lines that find the Airflow of the server, and what reads it."""
    found = (_HERE / "airflow.sh").read_text(encoding="utf-8")
    reads = (_HERE / "airflow_reads.py").read_text(encoding="utf-8")
    return f"reads={quoted(reads)}\n{found}"
