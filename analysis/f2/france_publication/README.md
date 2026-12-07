# When France's next-day data appears on ENTSO-E

ENTSO-E's API does not say when each value was published (`createdDateTime` is the time of the response). To give each French series a knowledge time, as D-032 does for the Spanish sources, `entsoe_probe.py` asks the API several times a day, on weekdays and at a weekend, and logs what is already there for delivery days D and D+1.

`python entsoe_probe.py OUT_DIR [--repeat N --every MINUTES]` needs `ENTSOE_API_TOKEN`; the token is never printed or logged. The log and the raw snapshots stay in the project's private folder, not in the repository (ENTSO-E terms of use are still to be confirmed).

| Series | API query | Regulation 543/2013 deadline |
|---|---|---|
| France day-ahead load forecast | A65, processType A01 | 6.1.B: 2 h before day-ahead gate closure (10:00 Madrid on D) |
| France day-ahead wind and solar forecast | A69, processType A01 | 14.1.D: 18:00 Brussels on D |
| France day-ahead generation forecast | A71, processType A01 | 14.1.C: 18:00 Brussels on D |
| Offered capacity FR to ES and ES to FR, implicit day-ahead | A31, auction A01, contract A01 | Annex / 11.1.A: 1 h before day-ahead gate closure (11:00 Madrid on D) |
| Forecasted capacity FR to ES and ES to FR, day-ahead | A61, contract A01 | 11.1.A: before allocation |
| France day-ahead price | A44, contract A01 | 12.1.D: 1 h after gate closure; D+1 comes from the same auction as Spain's price, so it is never a feature for D+1 |
