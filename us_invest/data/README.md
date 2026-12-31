# S&P 500 constituent snapshot

`sp500_2026-12-31.csv` is a frozen copy of the
[DataHub S&P 500 companies dataset](https://github.com/datasets/s-and-p-500-companies),
retrieved on 31 December 2026. The dataset derives its constituent list from
[Wikipedia's List of S&P 500 companies](https://en.wikipedia.org/wiki/List_of_S%26P_500_companies)
and its exchange mapping from the SEC. The dataset is distributed under
[CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/).
See the upstream [source and license notes](https://github.com/datasets/s-and-p-500-companies#source-and-licence).

The collector sorts this snapshot by ticker for stable one based batch positions.
Distinct share classes remain separate entries and share SEC facts by CIK.
To change membership, add a new dated snapshot and update the version and
workflow choices together. The list is a research universe and does not imply
availability on any brokerage.
