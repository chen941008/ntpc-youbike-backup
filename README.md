# NTPC YouBike 2.0 snapshot backup

Every five minutes, GitHub Actions saves one snapshot of the New Taipei City YouBike 2.0
open data ([source](https://data.ntpc.gov.tw/datasets/010E5B15-3823-4B20-B401-B1CF000550C5))
under `raw/ntpc-youbike2/YYYY/MM/DD/HHMMZ.json.gz` (UTC slot). Each file holds
`snapshot_slot`, `fetched_at` and the unmodified API response.

It backs up a course project's cloud collector, which pauses whenever its lab session closes.
Scheduled runs can start late or be skipped; `fetched_at` records the real fetch time.
The data is the city's open data; this repository adds no other information.
