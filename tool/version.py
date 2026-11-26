"""Print __version__ from wattwise_desktop/__init__.py without importing Qt."""
import re

src = open("wattwise_desktop/__init__.py", encoding="utf-8").read()
print(re.search(r'__version__\s*=\s*"([^"]+)"', src).group(1))
