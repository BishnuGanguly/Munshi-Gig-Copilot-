"""Probe (throwaway): the app's place finding, live, from Gachibowli, on spoken spellings."""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.core import maps, places, travel  # noqa: E402

HERE = (17.4401, 78.3489)                      # Gachibowli
EXPECT = {
    "Madhapur": (17.4483, 78.3915), "Nallagandla": (17.4710, 78.3101), "HITEC City": (17.4474, 78.3762),
    "Kondapur": (17.4600, 78.3640), "Kukatpally": (17.4948, 78.3996), "Financial District": (17.4140, 78.3420),
    "Jubilee Hills": (17.4316, 78.4072), "Lingampally": (17.4867, 78.3172), "Inorbit Mall": (17.4344, 78.3866),
    "Miyapur": (17.4968, 78.3614), "Tolichowki": (17.4003, 78.4118), "RK Beach": (17.7142, 83.3237),
    "Manikonda": (17.4135, 78.3744), "Mehdipatnam": (17.3946, 78.4393), "Charminar": (17.3616, 78.4746),
}
QUERIES = [("Madhapur", "Madhapur"), ("madapur", "Madhapur"), ("madha pur", "Madhapur"),
           ("Nalagandla", "Nallagandla"), ("Nallagandla", "Nallagandla"), ("nala gandla", "Nallagandla"),
           ("hi-tech city", "HITEC City"), ("hitech city", "HITEC City"), ("Hitec City", "HITEC City"),
           ("hi tech city", "HITEC City"), ("Kondapur", "Kondapur"), ("kondapoor", "Kondapur"),
           ("Kukatpally", "Kukatpally"), ("kukat palli", "Kukatpally"), ("Financial District", "Financial District"),
           ("Jubilee Hills", "Jubilee Hills"), ("Lingampally", "Lingampally"), ("lingam palli", "Lingampally"),
           ("Inorbit mall", "Inorbit Mall"), ("inorbit", "Inorbit Mall"), ("miyapur", "Miyapur"),
           # new
           ("towli chowky", "Tolichowki"), ("toli chowki", "Tolichowki"), ("Tolichowki", "Tolichowki"),
           ("RK Beach, Visakhapatnam", "RK Beach"), ("RK beach vizag", "RK Beach"), ("RK Beach", "RK Beach"),
           ("mani konda", "Manikonda"), ("mehdi patnam", "Mehdipatnam"), ("char minar", "Charminar")]
OK_KM = 2.5
client = maps.Geoapify(os.environ["GEOAPIFY_API_KEY"])
ok = 0
for q, want in QUERIES:
    f = travel.find_place(client, q, HERE)
    if f is None:
        print(f"BAD  {q!r:<28} nothing found")
        continue
    off = places.km(f.lat, f.lon, *EXPECT[want])
    good = off <= OK_KM
    ok += good
    print(f"{'OK ' if good else 'BAD'}  {q!r:<28} {off:5.1f} km off | {f.label()} (conf {f.confidence:.2f}, "
          f"{places.km(*HERE, f.lat, f.lon):.0f} km away)")
print(f"SCORE {ok}/{len(QUERIES)}  requests {client.requests}")
