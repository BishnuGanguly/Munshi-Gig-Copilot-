# "How far is X, and is it worth going?"

A rider asks, by voice, how far a place is and whether it pays to go there. Munshi answers with the road
distance and time from where the rider is now, then what **they** earned a day in that area lately against
their usual day. Maps apps know the road; only Munshi knows the rider's book, so the second half is the point.

> "Koramangala kitna door hai, jaana worth hai?"
> → "Koramangala, Bengaluru is about 6.2 km by road from you, around 17 minutes without traffic. On the 2 days you worked in
> Koramangala in the last 30 days, you earned ₹1,500 a day, ₹167 more than your usual ₹1,333."

"Where am I?" (`main kahan hoon`) uses the same action with no place: "You are near Indiranagar, Bengaluru."

Not a navigation helper: no turn-by-turn directions, and the time is without traffic (Geoapify has no live traffic), so the reply says so.

## How it is answered

| Step | Where | Notes |
|---|---|---|
| Understand | the model calls `how_far` with `place` as the rider said it | the only thing the model decides |
| Where the rider is | the latest row in `presence` with a position, at most 30 minutes old | the message's own location, sent by the page with Share location on |
| Where X is | `travel.find_place`: a name that sounds like one of the rider's city's areas is searched by that area's spelling (our centre if the service disagrees); otherwise Geoapify search, best-sounding of 5 results within 30 km, else anywhere in India | see *Spoken names* below |
| How far | Geoapify Routing, `mode=drive` | on failure: a straight line, said as such |
| Worth it | `analysis.analyze(group_by="area")` over the last 30 days, today excluded | the place is in an area if the area's name is in its name or address, or if it lies within 2.5 km of that area's centre (`places.locate`) |
| Wording | the plain renderer: the model only rewords | the number guard rejects any figure the English did not state |

All numbers come from code. The model never sees coordinates.

## Spoken names

Speech-to-text writes names as it hears them, and a place search takes text literally ("madapur" is a real
village 32 km from Madhapur). Three layers, measured live from Gachibowli on 21 spellings of Hyderabad
places (`scripts/probe_places.py`, run on a throwaway branch):

| Layer | What it does |
|---|---|
| The model | asked for the usual spelling of the place it passes |
| `places.match_area` | spelling-blind key (letters only, an h after a consonant dropped, doubled letters merged) and a 0.85 similarity against the rider's city's areas: "nala gandla" → Nallagandla, "kukat palli" → Kukatpally |
| `Geoapify.search` | 5 results within 30 km, the one whose name sounds most like what was said ("hi-tech city" is HITEC City, not a shop called "ZARA Hi-Fi"); if none, the most confident in India. A weak match (confidence < 0.5) only if its name clearly sounds right |

| | correct, of 21 |
|---|---|
| Geoapify as first shipped (11 of the first 15) | ~13 |
| nearby search alone | 13 |
| all three layers (without the model's help) | **21** |

A second live run added Tolichowki ("towli chowky" had given "Sikh Chowki"), RK Beach from Hyderabad
("RK beach vizag" had given "RK Society road" nearby) and three more areas: **29 of 30**. That run also
added the rule that a weak Geoapify match (its confidence under 0.5) is used only if its name clearly sounds
like what was said. The miss is a bare "RK Beach": OpenStreetMap also has an "RK beach" at Rushikonda,
11 km from the famous one; with the city in the question it is right, and the reply names Rushikonda.

The area list covers four cities' main areas; elsewhere the model's spelling and the nearby search carry it.

## When it cannot answer

| Situation | Reply |
|---|---|
| No `GEOAPIFY_API_KEY` | "Place questions are not set up on this server yet." |
| No recent shared position | asks to turn on Share location and ask again (nothing is sent to Geoapify) |
| Nothing found | asks for the name with the area or city |
| Found, but over 50 km away | gives the straight-line distance and says it is outside their city ("RK Beach, Visakhapatnam is about 528 km from you"), and asks for the name with the area if they meant a place nearby |
| Geoapify unsure (confidence < 0.5) | answers, and adds "If that is not the place you meant, say its name with the area." |
| Geoapify down, refused, over the limit | "I can't reach the map service right now." |
| No areas in the rider's entries / never worked there | says so; for the second, names their best area lately |
| One day of data there | answers, and adds "One day is only a rough guide." |

## Service, cost, privacy

- **Geoapify** free plan: 3,000 requests a day, no card. One question costs 2 requests (search, route); a
  repeated question within 6 hours costs none (in-memory cache). Over the limit Geoapify refuses; it does not bill.
- **Key:** `GEOAPIFY_API_KEY`, a Space secret (and in `.env` locally). Never logged: errors carry only the
  HTTP status. `/status` says whether it is set, never the value.
- **Privacy:** the rider's position goes to Geoapify only when they ask such a question, rounded to 3 decimals
  (about 110 m). The Share location tooltip says so. Nothing about their money is sent.
- **Swappable:** the three calls (`search`, `route`, `reverse`) are the whole interface; Ola Maps or Google
  could be added as another class with the same methods.

## Testing

- `tests/test_travel.py`: the client against replies shaped like Geoapify's documented ones (an httpx
  MockTransport), every row of the table above, the number guard on a reworded answer, and `/process` end to
  end with the phone's location on the message.
- `tests/eval/cases.json`: four routing cases (`hf-01`..`hf-04`) for the live model evaluation.
- **Live:** `scripts/check_maps.py` makes the 3 real requests from a point in Indiranagar and checks that each
  answer parses into what `travel.py` uses, with plausible values. The **Check maps** GitHub Action runs it on
  any push that changes the maps code, and by hand; it needs the `GEOAPIFY_API_KEY` repository secret.

## Later

- `worth` becomes "₹ an hour there" once duty start/stop (hours worked) exists.
- Name the rider's area in any city with `reverse`, so area insights work outside the four cities in
  `places.AREAS`.
