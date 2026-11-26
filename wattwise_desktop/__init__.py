"""WattWise desktop window for the Windows tray app (tray_app.py).

Same screens and design as the WattWise phone app: Overview, History, Settings.
The tray app owns polling and alerts; this package only shows data and asks the
server for extra pages (history, devices) on demand.
"""

# Bumping this (and adding a CHANGELOG.md entry) publishes a release on GitHub;
# installed copies update themselves to it.
__version__ = "1.0.0"
