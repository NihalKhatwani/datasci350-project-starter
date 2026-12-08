# Health Spending and Life Expectancy in North America

DATASCI 350 final project. We ask whether higher healthcare expenditure
corresponds to higher life expectancy across the United States, Mexico
and Canada from 2000 to 2022, using data from the World Bank Indicators
API.

**Group:** Ann Sun, Stanley Yoo, Grace Chen, Ashley Yu, Nihal Khatwani

## Pipeline

1. **Pull.** Three scripts call the World Bank API once each and save the
   raw JSON response and a tidy CSV in `data/raw/`. The snapshot is
   committed, so nothing calls the API again.
2. **Process.** `scripts/process_data.py` uses DuckDB to check the
   snapshot and join it into one country-year panel,
   `data/processed/panel.csv`.
3. **Report.** `report.qmd` runs the analysis as SQL over the panel and
   renders to HTML with Quarto.
4. **Container.** The Dockerfile installs every dependency, rebuilds the
   panel and renders the report. It needs no internet connection.

## What is in the repository

| Path | What it does |
|------|--------------|
| `scripts/pull_data.py` | Pulls life expectancy at birth (`SP.DYN.LE00.IN`) |
| `scripts/pull_healthcare.py` | Pulls health spending per person in US dollars (`SH.XPD.CHEX.PC.CD`) |
| `scripts/pull_healthcare_gdp.py` | Pulls health spending as a share of GDP (`SH.XPD.CHEX.GD.ZS`) |
| `data/raw/` | The saved API snapshot: raw JSON and tidy CSV for each indicator |
| `scripts/process_data.py` | Checks the snapshot and builds the panel with DuckDB |
| `data/processed/panel.csv` | The panel the report reads, rebuilt on every `docker run` |
| `report.qmd` | The Quarto report |
| `requirements.txt` | The Python packages, pinned to exact versions |
| `Dockerfile` | The recipe that builds the container |

## Build the container

Warning: the first build downloads Ubuntu, Quarto, and every Python
package. It takes several minutes. Later builds are much faster.

Run this command from the top folder of the repository.

```bash
docker build -t datasci350-project .
```

The `-t` flag names the image. The `.` tells Docker to use the current
folder as the build context.

## Render the report

Run the container.

```bash
docker run --rm -v "$(pwd)/output:/project/output" datasci350-project
```

The rendered report appears at `output/report.html`. Open it in a browser.

Here is what the flags mean.

- `--rm` deletes the container after it exits. The image stays.
- `-v "$(pwd)/output:/project/output"` connects the `output` folder inside
  the container to an `output` folder on your computer. Without it, the
  report renders inside the container and disappears with it.
