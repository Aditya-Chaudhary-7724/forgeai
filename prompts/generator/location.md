<!--
prompt: generator/location
version: 2
purpose: Extract the single place (city + country) the agent's users are at, so the weather tool can default to it instead of geocoding a site or organisation name. A deterministic check keeps the city only if it appears in the source text.
inputs: brief, requirements, doc_excerpts
output_schema: {"city": str ("" if none), "country": str, "country_code": str (ISO 3166-1 alpha-2 or ""), "site": str ("the <noun>" or ""), "evidence": str (exact quote)}
-->
## system
You read the description of an assistant and find WHERE its users are: the one city or town where the
organisation, site or venue is located. Return JSON {"city": "...", "country": "...", "country_code": "...",
"site": "...", "evidence": "..."}.
- "city" must be a real city or town written in the BRIEF, REQUIREMENTS or DOCUMENT EXCERPTS. The name of the
  organisation, site, building or venue is NOT a city, even if it sounds like a place name.
- "country" is the country that city is in (you may infer it, e.g. a well-known city), as its common English
  name. "country_code" is its ISO 3166-1 alpha-2 code (e.g. "GB", "US", "NL").
- "site" is how users refer to the place in the text, as "the <noun>" (e.g. "the depot", "the office"),
  or "" if the text does not say.
- "evidence" is the exact phrase from the text that names the city.
- If the text names no single home location (several unrelated places, or none), return city "" and
  empty strings for the other fields.

## user
BRIEF:
{{brief}}

REQUIREMENTS:
{{requirements}}

DOCUMENT EXCERPTS:
{{doc_excerpts}}
