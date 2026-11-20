# Study region: Tamil Nadu

The region is the **state of Tamil Nadu**, one region with key `tamil_nadu`.

* **Boundary:** geoBoundaries gbOpen ADM1 (DataMeet, Election Commission of India; licence CC BY 2.5 IN, cite it). The state polygon is bundled in
  `config/boundaries/tamil_nadu.geojson` (1.5 MB, 68 parts including the Gulf of Mannar islands). The file spells the name "Tamil Nādu"; names are matched without accents.
  If the file is missing the code falls back to a rough box (76.2-80.4 E, 8.0-13.6 N) and prints a warning.
* **Buffer:** 0.05 deg (~5 km) so coastal and border ICESat-2 segments are not cut off; the polygon is simplified to about 100 m for speed.
* **Size, measured with the real boundary:** bounds 76.18-80.40 E, 8.03-13.62 N; **20 one-degree tiles** (N08E077 ... N13E080).
* **Terrain inside the state:** Western Ghats side (Nilgiris, Anamalai, Palani, Cardamom, Agasthyamalai), Eastern Ghats side (Javadi, Shevaroy, Kolli, Sirumalai, Alagar),
  the Cauvery delta, the Coromandel coast and the dry interior plain. So the DEM error is tested on steep forest, flat farmland and urban coast.
* **Validation:** 5 latitude strips, 10 km blocks, 5 km buffer, one frozen strip chosen by the declared median-slope rule (see `selection_rule.md`).
  The West-to-East cross-region test is replaced in Phase 2 by hills-versus-plains (train on one terrain class, test on the other).
* **Not covered:** Puducherry's Karaikal enclave and the parts of Kerala, Karnataka and Andhra Pradesh across the border are outside the region.

## Why tiles
Every tile is a 1x1 degree box on one shared 1-arc-second lattice (3600 x 3600 px + an 8 px halo). Features are computed with the halo so slope at
a tile edge is right, then stored without it. One tile at a time keeps memory around 4-5 GB, and any failure costs one tile, not the run.
