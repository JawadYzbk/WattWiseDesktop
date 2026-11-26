"""Print the CHANGELOG.md section for a version (used as the GitHub release notes)."""
import re
import sys

version = sys.argv[1].lstrip("v")
text = open("CHANGELOG.md", encoding="utf-8").read()
m = re.search(rf"^## {re.escape(version)}\s*$(.*?)(?=^## |\Z)", text, re.M | re.S)
body = m.group(1).strip() if m else "Bug fixes and improvements."
sys.stdout.reconfigure(encoding="utf-8")
print(body)
print("\n---\nInstalled copies update themselves. New install: unzip `WattWise-win64.zip` and run "
      r"`WattWise\WattWise.exe`.")
