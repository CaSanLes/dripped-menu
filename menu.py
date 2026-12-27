#!/usr/bin/env python3
"""Mark TV menu items as sold out or available, and publish the change.

  ./menu.py                 list items and their status
  ./menu.py out ramen       show "Sold Out" instead of the price
  ./menu.py in ramen        make it available again

The state lives in index.html as class="sold-out" on the item's <li>, inside #stage,
because the TVs patch #stage in place without leaving fullscreen.
"""

from __future__ import annotations

import argparse
import html
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

REPO = Path(__file__).resolve().parent
MENU = REPO / "index.html"
ITEM = re.compile(
    r'<li data-item="(?P<id>[a-z0-9-]+)"(?P<out> class="sold-out")?>'
    r'(?=\s*<span class="name">(?P<name>[^<]+))'
)


class MenuError(Exception):
    """A problem the user can act on."""


@dataclass(frozen=True)
class Item:
    id: str
    name: str
    sold_out: bool


def parse_items(page: str) -> list[Item]:
    items = [
        Item(m["id"], html.unescape(m["name"]).strip(), m["out"] is not None)
        for m in ITEM.finditer(page)
    ]
    if not items or len(items) != len(re.findall(r"<li[\s>]", page)):
        raise MenuError("Hay platos en index.html sin data-item o con otro formato.")
    if len({item.id for item in items}) != len(items):
        raise MenuError("Hay dos platos con el mismo data-item en index.html.")
    return items


def find_item(items: list[Item], query: str) -> Item:
    wanted = " ".join(query.lower().replace("-", " ").split())
    if not wanted:
        raise MenuError("Indica el nombre del plato.")
    for item in items:
        if wanted in (item.id.replace("-", " "), item.name.lower()):
            return item
    matches = [
        i for i in items if wanted in i.name.lower() or wanted in i.id.replace("-", " ")
    ]
    if len(matches) == 1:
        return matches[0]
    if matches:
        raise MenuError(
            f"«{query}» coincide con varios: " + ", ".join(i.id for i in matches)
        )
    raise MenuError(
        f"No encuentro «{query}». Platos: " + ", ".join(i.id for i in items)
    )


def set_sold_out(page: str, item_id: str, sold_out: bool) -> str:
    tag = f'<li data-item="{item_id}"' + (' class="sold-out">' if sold_out else ">")
    return ITEM.sub(lambda m: tag if m["id"] == item_id else m[0], page)


def git(*args: str) -> str:
    result = subprocess.run(
        ["git", *args], cwd=REPO, capture_output=True, text=True, check=False
    )
    if result.returncode != 0:
        raise MenuError(f"Falló git {args[0]}:\n{result.stderr.strip()}")
    return result.stdout.strip()


def update(query: str, sold_out: bool) -> str:
    if git("branch", "--show-current") != "main":
        raise MenuError("El repo del menú no está en la rama main.")
    if git("status", "--porcelain", "--", MENU.name):
        raise MenuError(
            "index.html tiene cambios sin commitear; no los publico por accidente."
        )
    git("pull", "--ff-only")
    page = MENU.read_text(encoding="utf-8")
    item = find_item(parse_items(page), query)
    status = "SOLD OUT" if sold_out else "disponible"
    if item.sold_out != sold_out:
        MENU.write_text(set_sold_out(page, item.id, sold_out), encoding="utf-8")
        verb = "mark {} sold out" if sold_out else "mark {} available"
        git("commit", "-m", f"chore(menu): {verb.format(item.id)}", "--", MENU.name)
    # Always push: a previous run may have committed and then lost the connection.
    git("push", "origin", "main")
    return f"{item.name}: {status}. Publicado; las TVs lo muestran en unos 30 minutos."


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Disponibilidad de platos en el menú de las TVs."
    )
    parser.add_argument(
        "action", nargs="?", choices=["list", "out", "in"], default="list"
    )
    parser.add_argument("item", nargs="*", help="nombre o parte del nombre del plato")
    args = parser.parse_args()
    try:
        if args.action == "list":
            lines = [
                f"{'SOLD OUT  ' if i.sold_out else 'disponible'}  {i.id:<18} {i.name}"
                for i in parse_items(MENU.read_text(encoding="utf-8"))
            ]
            message = "\n".join(lines)
        else:
            message = update(" ".join(args.item), args.action == "out")
    except MenuError as error:
        sys.stderr.write(f"{error}\n")
        return 1
    sys.stdout.write(f"{message}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
