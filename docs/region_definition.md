# Study region: Western and Eastern Ghats

The region is defined by **two crest lines buffered into corridors**, not by rectangles. A rectangle over the Ghats would be ~2.8 billion
pixels, mostly coast and plateau that are not Ghats; the corridors are 235 M (Western) and 362 M (Eastern) pixels.
Everything is in `config/regions.yaml` and can be edited; `uv run pytest tests/unit/test_regions_grid.py` re-checks the end points.

| | Western Ghats | Eastern Ghats |
|---|---|---|
| North end | near the Tapti, just south of the Satpura range (Gujarat-Maharashtra border), ~21.2 N | north of the Mahanadi, northern Odisha (Similipal, ~21.7 N) |
| South end | Swamithoppe / Kanyakumari (Cape Comorin), ~8.15 N | Vaigai / Cauvery basin in Tamil Nadu (Javadi-Shevaroy-Kalrayan-Pachamalai hills), ~10 N |
| Meeting point | the Nilgiris incl. the Biligiriranga hills (~11.5 N, 76.7-77.5 E): the two corridors overlap here |
| States | Gujarat, Maharashtra, Goa, Karnataka, Kerala, Tamil Nadu | Odisha, Andhra Pradesh, Telangana, Karnataka (south-east), Tamil Nadu |
| Corridor half-width | 0.6 deg (~65 km) | 0.75 deg (~80 km; the Eastern Ghats are broken and wider) |
| 1-degree tiles | 40 | 51 (85 together, 6 shared near the Nilgiris) |

**Tamil Nadu is in both regions**: the west of the state belongs to the Western corridor (Nilgiris, Anamalai, Palani, Cardamom, Agasthyamalai),
the north and centre to the Eastern corridor (Javadi, Yelagiri, Shevaroy, Kalrayan, Pachamalai, Kolli). Where corridors overlap a point goes to
the region whose crest line is nearer; the split is by crest-line distance, not by district.

**Honest limits.** The crest lines are drawn from hill names and published descriptions; they are NOT an official boundary. Check them by
plotting once (`config/regions.yaml` has the coordinates) and widen or move a point if a known range falls outside. The Eastern Ghats also include
south-west Odisha (Koraput), which lies inside the 0.75 deg corridor only partly: extend `main_chain` if you need it.

## Why tiles
Every tile is a 1x1 degree box on one shared 1-arc-second lattice (3600 x 3600 px + an 8 px halo). Features are computed with the halo so slope at
a tile edge is right, then stored without it. One tile at a time keeps memory around 4-5 GB, and any failure costs one tile, not the run.
