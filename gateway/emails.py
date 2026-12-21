"""Emails the kit sends, as one shared layout and a function per message.

Each function returns (subject, html, text). The HTML is built for email clients, not browsers:
tables for layout, inline styles, no web fonts or CSS masks, a light and a dark scheme, and a plain
text part that says everything the HTML says. Every value put into a message is escaped.

Preview them all:  python -m gateway.emails /tmp/emails   (writes one .html per message)
"""

import os
import sys
from html import escape
from pathlib import Path

KIT_URL = os.environ.get("KIT_URL", "https://kit.asumics.online").rstrip("/")

# the portal's own tokens, checked for contrast on white (and on the dark card in dark mode)
INK, MUTED, FAINT, LINE, PAGE, ACCENT = "#16181d", "#45484d", "#5b5f66", "#e4e6ea", "#f4f5f7", "#c2410c"
FONT = "'Radio Canada Big', -apple-system, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif"
MONO = "'JetBrains Mono', ui-monospace, SFMono-Regular, Menlo, Consolas, monospace"


def _button(label: str, url: str) -> str:
    return (f'<table role="presentation" cellpadding="0" cellspacing="0" border="0" style="margin:22px 0 20px">'
            f'<tr><td bgcolor="{ACCENT}" style="border-radius:8px">'
            f'<a href="{escape(url)}" class="btn" style="display:inline-block;padding:13px 22px;font:600 15px/20px {FONT};'
            f'color:#ffffff;text-decoration:none;border-radius:8px">{escape(label)}</a></td></tr></table>')


def _facts(rows: list[tuple[str, str]]) -> str:
    """Label and value pairs, for the things a person will look for (address, branch, time)."""
    cells = "".join(
        f'<tr><td style="padding:10px 0;border-top:1px solid {LINE};font:14px/20px {FONT};color:{FAINT};width:38%"'
        f' class="muted">{escape(k)}</td><td style="padding:10px 0;border-top:1px solid {LINE};font:600 14px/20px {FONT};'
        f'color:{INK}" class="ink">{escape(v)}</td></tr>' for k, v in rows)
    return f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="margin:20px 0 4px">{cells}</table>'


def _p(text: str) -> str:
    return f'<p style="margin:0 0 14px;font:16px/25px {FONT};color:{MUTED}" class="body">{text}</p>'


def layout(title: str, body: str, preheader: str, why: str) -> str:
    """The shared frame: brand line, a white card with the message, the skyline, and why they got it."""
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="color-scheme" content="light dark"><meta name="supported-color-schemes" content="light dark">
<title>{escape(title)}</title>
<style>
  @media (max-width:600px) {{ .card {{ padding:28px 22px !important }} .wrap {{ padding:16px 8px !important }} }}
  @media (prefers-color-scheme:dark) {{
    .page {{ background:#0f1013 !important }} .card {{ background:#1a1c21 !important }}
    .ink, h1 {{ color:#f1f2f4 !important }} .body, .muted {{ color:#b8bcc4 !important }}
    .code {{ background:#25282e !important; color:#f1f2f4 !important }} .foot {{ color:#9aa0a8 !important }}
    .ink {{ color:#f1f2f4 !important }} td.ink, td.muted {{ border-top-color:#2c2f36 !important }} .sky {{ opacity:.3 }}
  }}
  a.btn:hover {{ background:#9a3412 !important }}
</style></head>
<body style="margin:0;padding:0;background:{PAGE}" class="page">
<div style="display:none;max-height:0;overflow:hidden;opacity:0;color:transparent">{escape(preheader)}&#847;&#847;&#847;</div>
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" bgcolor="{PAGE}" class="page">
<tr><td align="center" class="wrap" style="padding:32px 16px">
  <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="max-width:560px">
    <tr><td style="padding:0 4px 16px;font:700 16px/22px {FONT};color:{INK}" class="ink">
      <span style="color:{ACCENT};font-size:20px">&#10033;</span>&nbsp; shared toolkit</td></tr>
    <tr><td class="card" bgcolor="#ffffff" style="background:#ffffff;border-radius:16px;padding:36px 36px 0">
      <h1 style="margin:0 0 16px;font:700 24px/30px {FONT};color:{INK}">{escape(title)}</h1>
      {body}
      <img src="{KIT_URL}/static/email/skyline.png" width="488" alt="" class="sky" style="display:block;width:100%;max-width:488px;height:auto;margin-top:28px;border:0">
    </td></tr>
    <tr><td style="padding:18px 4px 0;font:13px/20px {FONT};color:{FAINT}" class="foot">
      {escape(why)}<br>ASU-MICS-2028 shared toolkit, <a href="{KIT_URL}" style="color:{FAINT}">kit.asumics.online</a></td></tr>
  </table>
</td></tr></table>
</body></html>"""


def _text(title: str, lines: list[str], why: str) -> str:
    return "\n\n".join([title, *lines, "--", why, f"ASU-MICS-2028 shared toolkit, {KIT_URL}"]) + "\n"


# ---------- the messages ----------

def sign_in_code(code: str, minutes: int = 10) -> tuple[str, str, str]:
    title = "Your sign-in code"
    code_block = (f'<div class="code" style="margin:8px 0 18px;padding:18px 20px;border-radius:10px;background:{PAGE};'
                  f'font:600 32px/38px {MONO};letter-spacing:8px;color:{INK};text-align:center">{escape(code)}</div>')
    body = (_p("Type this code on the sign-in page to open the console.") + code_block +
            _p(f"It works once, for {minutes} minutes. If you didn't ask for it, you can ignore this email; "
               "nobody can sign in without the code."))
    why = "You asked to sign in to the class toolkit."
    return (f"{code} is your toolkit sign-in code", layout(title, body, f"{code} works for {minutes} minutes", why),
            _text(title, [f"Your code: {code}", f"It works once, for {minutes} minutes. If you didn't ask for it, "
                          "ignore this email."], why))


def _days(n: int) -> str:
    return f"{n} day" if n == 1 else f"{n} days"


def lease_ending(stack: str, env: str, address: str, days_left: int, stack_id: str) -> tuple[str, str, str]:
    title = f"{stack} {env} stops in {_days(days_left)}"
    url = f"{KIT_URL}/console/stacks/{stack_id}"
    body = (_p(f"Nobody has deployed {escape(stack)} {escape(env)} or pressed Keep running for a while, so it stops "
               f"in {_days(days_left)} to free memory for other groups.") +
            _facts([("Address", address), ("Environment", env), ("Stops in", _days(days_left))]) +
            _button("Keep it running", url) +
            _p("A stopped environment keeps its build and its data. You can start it again from the same page."))
    why = f"You're in the group that owns {stack}."
    return (title, layout(title, body, f"Press Keep running if your group still uses {address}", why),
            _text(title, [f"{address} stops in {_days(days_left)} unless someone deploys it or presses Keep running.",
                          f"Keep it running: {url}", "A stopped environment keeps its build and its data."], why))


def env_stopped(stack: str, env: str, address: str, stack_id: str, deleted_in_days: int = 30) -> tuple[str, str, str]:
    title = f"{stack} {env} has stopped"
    url = f"{KIT_URL}/console/stacks/{stack_id}"
    body = (_p(f"Its lease ran out, so {escape(address)} is off and its memory went back to the class. "
               "The build and the data are kept.") +
            _facts([("Address", address), ("Environment", env), ("Removed after", f"{_days(deleted_in_days)} stopped")]) +
            _button("Start it again", url) +
            _p(f"If nobody starts it within {deleted_in_days} days, the app is removed from the server. "
               "Your repo on GitHub is never touched."))
    why = f"You're in the group that owns {stack}."
    return (title, layout(title, body, f"{address} is off. Start it again from the console", why),
            _text(title, [f"{address} stopped when its lease ran out. The build and data are kept.",
                          f"Start it again: {url}",
                          f"Not started within {deleted_in_days} days, it's removed. Your repo is never touched."], why))


def build_failed(stack: str, env: str, branch: str, problem: str, fix: str, stack_id: str) -> tuple[str, str, str]:
    title = f"{stack} {env} didn't deploy"
    url = f"{KIT_URL}/console/stacks/{stack_id}"
    body = (_p(f"The last deploy of <strong class=\"ink\" style=\"color:{INK}\">{escape(branch)}</strong> stopped: "
               f"{escape(problem.lower())}. What was running before keeps running.") +
            _facts([("Problem", problem), ("Branch", branch), ("Environment", env)]) +
            _p(f"<strong class=\"ink\" style=\"color:{INK}\">What to try:</strong> {escape(fix)}") +
            _button("Open the stack", url))
    why = f"You're in the group that owns {stack}."
    return (title, layout(title, body, f"{problem}. {fix}", why),
            _text(title, [f"The deploy of {branch} stopped: {problem}.", f"What to try: {fix}", f"Open the stack: {url}"],
                  why))


def github_linked(login: str, groups: list[str]) -> tuple[str, str, str]:
    title = "GitHub is linked"
    listed = ", ".join(groups) if groups else "none yet"
    body = (_p(f"The toolkit now knows you as <strong class=\"ink\" style=\"color:{INK}\">{escape(login)}</strong> on GitHub. "
               "Your groups follow your GitHub teams, so joining or leaving a team updates them within 10 minutes.") +
            _facts([("GitHub user", login), ("Your groups", listed)]) +
            _button("See your stacks", f"{KIT_URL}/console/stacks") +
            _p("We keep your GitHub username only, never a token. If this wasn't you, tell a system admin."))
    why = "You linked GitHub from the class toolkit."
    return (title, layout(title, body, f"Signed in to GitHub as {login}. Groups: {listed}", why),
            _text(title, [f"GitHub user: {login}", f"Your groups: {listed}",
                          "We keep your username only, never a token. If this wasn't you, tell a system admin."], why))


SAMPLES = {
    "sign-in-code": lambda: sign_in_code("482913"),
    "lease-ending": lambda: lease_ending("ayamra", "staging", "nlp3-ayamra-staging.asumics.online", 2, "a1b2c3d4"),
    "env-stopped": lambda: env_stopped("ayamra", "dev", "nlp3-ayamra-dev.asumics.online", "a1b2c3d4"),
    "build-failed": lambda: build_failed("ayamra", "production", "main", "Killed for memory (exit 137)",
                                         "It used more than its 1024 MB. Raise memory on the environment, up to 2048 MB, "
                                         "or load less at start.", "a1b2c3d4"),
    "github-linked": lambda: github_linked("eugene-sewor", ["nlp-group-3", "se-company-a"]),
}

if __name__ == "__main__":
    out = Path(sys.argv[1] if len(sys.argv) > 1 else "email-previews")
    out.mkdir(parents=True, exist_ok=True)
    for name, make in SAMPLES.items():
        subject, html, text = make()
        (out / f"{name}.html").write_text(html)
        (out / f"{name}.txt").write_text(f"Subject: {subject}\n\n{text}")
    print(f"wrote {len(SAMPLES)} emails to {out}")
