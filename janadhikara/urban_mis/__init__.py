"""Urban MIS: the line-listing forms (Settlement > Street > Household > Person, and the consent of each adult).

Unlike a city pack, this module replaces nothing: it is shown on any site as its own Home card ("Urban MIS"), created
switched off so that each site can turn it on to try it (App Module Group > Enabled)."""

# The record forms (not the masters or tables): partner-isolated, kept on the phone for offline work.
# Read by security.py, offline.py and hooks.py.
URBAN_RECORDS = (
	"Urban Settlement",
	"Urban Street",
	"Urban Household",
	"Urban Person",
	"Urban Consent",
)
