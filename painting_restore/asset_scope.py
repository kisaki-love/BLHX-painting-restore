"""Bundle naming rules shared by the resource catalog and exporters."""
import re


_CENSORED_VARIANT = re.compile(r"(?:^|[_-])(?:hx\d*|shophx|buildhx)(?=$|[_\-.])", re.I)
_NPC_PAINTING = re.compile(r"^npc|[_-]npc(?=$|[_-])", re.I)


def is_censored_variant(name):
    return bool(_CENSORED_VARIANT.search(name))


def is_censored_path(path):
    return any(is_censored_variant(part) for part in re.split(r"[/\\]", path))


def is_npc_painting(name):
    return bool(_NPC_PAINTING.search(name))
