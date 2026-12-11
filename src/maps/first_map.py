"""Build the first interactive map: where people live and work around Tesla's zone.

Run from the project root:  python -m src.maps.first_map
Writes figures/week1_map.html (open it in any browser).
"""

from pathlib import Path

import branca.colormap as cm
import folium
import geopandas as gpd
import numpy as np
import pandas as pd
import shapely
from branca.element import MacroElement
from jinja2 import Template

PROJECT_ROOT = Path(__file__).resolve().parents[2]
PROCESSED = PROJECT_ROOT / "data" / "processed"
BOUNDARIES = PROJECT_ROOT / "research" / "boundaries"
PRE_PATH = BOUNDARIES / "dallas_2026-11-20_pre_expansion.geojson"
CURRENT_PATH = BOUNDARIES / "dallas_2026-11-25_current.geojson"
OUTPUT_PATH = PROJECT_ROOT / "figures" / "week1_map.html"

TESLA_RED = "#E31937"
TITLE = "Where people live and work around Tesla's Dallas Robotaxi zone"
SUBTITLE = (
    "Sources: Census ACS 2020-24, LEHD LODES 2024 jobs. "
    "Robotaxi zone traced from Tesla's public map, so it is approximate."
)

# Plain-language zone names for the tooltip (the grid file uses codes).
ZONE_WORDS = {
    "served_before_nov25": "Inside Tesla zone before Nov 25",
    "added_nov25": "Added to Tesla zone on Nov 25",
    "outside": "Outside Tesla zone",
}

# One sequential family (blues) for both "how many" maps, and a brown-to-teal
# diverging palette for growth. We avoid red here because red is the zone outline.
BLUES = ["#eff3ff", "#c6dbef", "#9ecae1", "#6baed6", "#4292c6", "#2171b5", "#084594"]
BROWN_TEAL = ["#8c510a", "#bf812d", "#dfc27d", "#f6e8c3", "#c7eae5", "#80cdc1", "#35978f", "#01665e"]

COORD_PRECISION = 0.00001  # about 1 meter; plenty for hexes, keeps the file small


# ---------- pure helpers (tested in tests/test_maps.py) ----------

def quantile_breaks(values, n_bins):
    """Break points so each color covers about the same NUMBER of hexes.

    Population and jobs are very skewed (a few downtown hexes are huge), so
    equal-width bins would paint almost every hex the palest color. Quantile bins
    spread the colors evenly across hexes. Returns n_bins + 1 increasing numbers.
    """
    values = pd.Series(values).dropna()
    breaks = np.quantile(values, np.linspace(0, 1, n_bins + 1))
    breaks = np.unique(breaks)  # duplicate quantiles would break the color scale
    if len(breaks) < 2:  # all values equal: widen so the scale still works
        breaks = np.array([breaks[0], breaks[0] + 1])
    return [float(b) for b in breaks]


def diverging_breaks(values, bins_per_side):
    """Quantile breaks for losses and gains separately, meeting exactly at 0.

    Using 0 as a break makes the color change right where "lost people" turns
    into "gained people", which is the whole point of a diverging palette.
    """
    values = pd.Series(values).dropna()
    losses = values[values < 0]
    gains = values[values > 0]
    low = quantile_breaks(losses, bins_per_side)[:-1] if len(losses) else [-1.0]
    high = quantile_breaks(gains, bins_per_side)[1:] if len(gains) else [1.0]
    return low + [0.0] + high


def format_number(value, decimals=0):
    """Thousands separators, or 'n/a' for missing values (used in tooltips)."""
    if pd.isna(value):
        return "n/a"
    return f"{value:,.{decimals}f}"


def format_signed(value):
    """Whole number with an explicit + for gains, e.g. '+1,204' or '-310'."""
    if pd.isna(value):
        return "n/a"
    return f"{value:+,.0f}"


def format_growth_pct(value):
    """Percent growth with a sign, or 'n/a' when 2019 population was too small."""
    if pd.isna(value):
        return "n/a (few people in 2019)"
    # Round first so tiny changes like -0.4% show as "0%" instead of an odd "-0%".
    rounded = round(value)
    return "0%" if rounded == 0 else f"{rounded:+,.0f}%"


# ---------- data loading ----------

def load_hex_table():
    """Join grid + jobs + ACS, drop empty hexes, and add tooltip text columns."""
    grid = gpd.read_file(PROCESSED / "hex_grid.geojson")
    jobs = pd.read_csv(PROCESSED / "hex_jobs.csv")
    acs = pd.read_csv(PROCESSED / "hex_acs.csv")
    keep = ["h3_id", "pop_latest", "pop_growth_abs", "pop_growth_pct", "pop_density_per_sqmi"]
    table = grid.merge(jobs[["h3_id", "jobs"]], on="h3_id", how="left")
    table = table.merge(acs[keep], on="h3_id", how="left")
    table[["jobs", "pop_latest"]] = table[["jobs", "pop_latest"]].fillna(0)

    # Hexes with nobody living or working there (fields, lakes) only add file size.
    table = table[(table["pop_latest"] > 0) | (table["jobs"] > 0)].copy()

    # Round the coordinates so the HTML file stays small.
    table["geometry"] = shapely.set_precision(table.geometry.values, COORD_PRECISION)

    table["pop_txt"] = table["pop_latest"].map(format_number)
    table["density_txt"] = table["pop_density_per_sqmi"].map(format_number)
    table["jobs_txt"] = table["jobs"].map(format_number)
    table["growth_txt"] = table["pop_growth_abs"].map(format_signed)
    table["growth_pct_txt"] = table["pop_growth_pct"].map(format_growth_pct)
    table["zone_txt"] = table["zone"].map(ZONE_WORDS)
    # Rounded numbers used only for coloring (smaller than 15 decimals each).
    for col in ["pop_density_per_sqmi", "jobs", "pop_growth_abs"]:
        table[col] = table[col].round(1)
    return table[["h3_id", "pop_txt", "density_txt", "jobs_txt", "growth_txt",
                  "growth_pct_txt", "zone_txt", "pop_density_per_sqmi", "jobs",
                  "pop_growth_abs", "geometry"]]


# ---------- map pieces ----------

def make_layer_spec(table):
    """Describe the three metric layers: name, column, colormap, legend text."""
    # Colors are chosen from the hexes that actually have a value (not the zeros).
    density = table.loc[table["pop_density_per_sqmi"] > 1, "pop_density_per_sqmi"]
    jobs = table.loc[table["jobs"] > 0, "jobs"]
    growth = table.loc[table["pop_growth_abs"].abs() >= 1, "pop_growth_abs"]

    def step(colors, breaks):
        return cm.StepColormap(colors, index=breaks, vmin=breaks[0], vmax=breaks[-1])

    dens_breaks = quantile_breaks(density, len(BLUES))
    job_breaks = quantile_breaks(jobs, len(BLUES))
    growth_breaks = diverging_breaks(growth, 4)
    return [
        {"name": "Population density (people/sq mi)", "col": "pop_density_per_sqmi",
         "cmap": step(BLUES[: len(dens_breaks) - 1], dens_breaks), "min_visible": 1,
         "caption": "Residents per square mile. Darker = more crowded. "
                    "Each shade holds about the same number of hexes."},
        {"name": "Jobs per hex", "col": "jobs",
         "cmap": step(BLUES[: len(job_breaks) - 1], job_breaks), "min_visible": 1,
         "caption": "Jobs located in each hex (by workplace). Darker = more jobs. "
                    "Each shade holds about the same number of hexes."},
        {"name": "Population growth since 2019 (people added)", "col": "pop_growth_abs",
         "cmap": step(BROWN_TEAL[: len(growth_breaks) - 1], growth_breaks), "min_visible": None,
         "caption": "People added since 2019. Teal = gained residents, brown = lost residents, "
                    "pale = little change."},
    ]


def colorize(spec):
    """Return a Leaflet style function for one metric layer."""
    column, cmap, min_visible = spec["col"], spec["cmap"], spec["min_visible"]

    def style(feature):
        value = feature["properties"][column]
        if value is None:
            return {"fillOpacity": 0, "weight": 0}
        # Transparent where there is (almost) nothing to show.
        if min_visible is not None and value < min_visible:
            return {"fillOpacity": 0, "weight": 0}
        if min_visible is None and abs(value) < 1:
            return {"fillOpacity": 0, "weight": 0}
        return {"fillColor": cmap(value), "fillOpacity": 0.7, "weight": 0}

    return style


def add_metric_layer(fmap, table, spec, show):
    """One toggleable FeatureGroup holding all hexes, colored by one metric."""
    group = folium.FeatureGroup(name=spec["name"], show=show, overlay=True)
    folium.GeoJson(
        table.to_json(),
        style_function=colorize(spec),
        tooltip=folium.GeoJsonTooltip(
            fields=["zone_txt", "pop_txt", "density_txt", "jobs_txt", "growth_txt", "growth_pct_txt"],
            aliases=["Zone", "Population", "People per sq mi", "Jobs",
                     "Growth since 2019", "Growth %"],
            sticky=False,
        ),
    ).add_to(group)
    group.add_to(fmap)
    return group


def add_boundary(fmap, path, name, color, dash):
    """Outline only (no fill). className lets CSS make it ignore the mouse."""
    outline = folium.FeatureGroup(name=name, overlay=True, show=True)
    folium.GeoJson(
        gpd.read_file(path)[["geometry"]].to_json(),
        style_function=lambda _f: {"fill": False, "color": color, "weight": 3,
                                   "dashArray": dash, "className": "zone-outline"},
    ).add_to(outline)
    outline.add_to(fmap)
    return outline


def title_html():
    return f"""
    <div style="position:fixed; top:10px; left:50%; transform:translateX(-50%); z-index:9999;
         background:rgba(255,255,255,0.95); padding:8px 16px; border-radius:6px;
         box-shadow:0 1px 4px rgba(0,0,0,0.3); font-family:Arial,sans-serif; text-align:center;
         max-width:60%;">
      <div style="font-size:18px; font-weight:bold;">{TITLE}</div>
      <div style="font-size:11px; color:#555;">{SUBTITLE}</div>
    </div>
    <style>.zone-outline {{ pointer-events: none; }}</style>
    """


def legend_html(index, spec):
    """A small HTML legend (swatches + caption); the script below shows one at a time."""
    cmap = spec["cmap"]
    edges = list(cmap.index)
    rows = ""
    for i, color in enumerate(cmap.colors):
        low, high = edges[i], edges[i + 1]
        rows += (f'<div><span style="display:inline-block;width:18px;height:12px;'
                 f'background:{color};margin-right:6px;"></span>{low:,.0f} to {high:,.0f}</div>')
    display = "block" if index == 0 else "none"
    return f"""
    <div id="legend-{index}" style="display:{display}; position:fixed; bottom:30px; left:10px;
         z-index:9999; background:rgba(255,255,255,0.95); padding:8px 12px; border-radius:6px;
         box-shadow:0 1px 4px rgba(0,0,0,0.3); font-family:Arial,sans-serif; font-size:12px;
         max-width:260px;">
      <div style="font-weight:bold; margin-bottom:4px;">{spec["name"]}</div>
      <div style="color:#555; margin-bottom:6px;">{spec["caption"]}</div>{rows}
    </div>"""


class LegendSwitcher(MacroElement):
    """JavaScript: show the legend of whichever metric layer is switched on, and
    keep the zone outlines on top of the colored hexes."""

    _template = Template("""
    {% macro script(this, kwargs) %}
    (function() {
      var map = {{ this.map_name }};
      var legends = {{ this.legend_map }};      // layer variable name -> legend element id
      var outlines = [{{ this.outline_names }}];
      map.on('overlayadd', function(e) {
        Object.keys(legends).forEach(function(k) {
          var el = document.getElementById(legends[k]);
          if (window[k] === e.layer) { el.style.display = 'block'; }
        });
        outlines.forEach(function(name) { window[name].eachLayer(function(l) { l.bringToFront && l.bringToFront(); }); });
      });
      map.on('overlayremove', function(e) {
        Object.keys(legends).forEach(function(k) {
          if (window[k] === e.layer) { document.getElementById(legends[k]).style.display = 'none'; }
        });
      });
    })();
    {% endmacro %}
    """)

    def __init__(self, map_name, legend_map, outline_names):
        super().__init__()
        self._name = "LegendSwitcher"
        self.map_name = map_name
        self.legend_map = legend_map
        self.outline_names = outline_names


def build_map():
    table = load_hex_table()
    pre = gpd.read_file(PRE_PATH)
    current = gpd.read_file(CURRENT_PATH)
    center = current.union_all().centroid
    fmap = folium.Map(location=[center.y, center.x], zoom_start=10,
                      tiles=None, control_scale=True)
    # Esri's light-gray canvas: a quiet basemap that needs no API key. (CARTO's tiles
    # now show an "API KEY REQUIRED" watermark, so we switched away from them.)
    folium.TileLayer(
        tiles="https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Light_Gray_Base/MapServer/tile/{z}/{y}/{x}",
        attr="Tiles &copy; Esri &mdash; Esri, DeLorme, NAVTEQ", name="Light basemap",
        control=False,
    ).add_to(fmap)

    specs = make_layer_spec(table)
    groups = [add_metric_layer(fmap, table, spec, show=(i == 0)) for i, spec in enumerate(specs)]

    # Outlines are added last so they draw on top and sit at the bottom of the control.
    before = add_boundary(fmap, PRE_PATH, "Tesla zone before Nov 25", "#444444", "8 6")
    now = add_boundary(fmap, CURRENT_PATH, "Tesla zone now (since Nov 25)", TESLA_RED, None)

    page = fmap.get_root().html
    page.add_child(folium.Element(title_html()))
    for i, spec in enumerate(specs):
        page.add_child(folium.Element(legend_html(i, spec)))
    legend_map = {g.get_name(): f"legend-{i}" for i, g in enumerate(groups)}
    outline_names = ", ".join(f"'{g.get_name()}'" for g in (before, now))
    fmap.add_child(folium.LayerControl(collapsed=False))
    fmap.add_child(LegendSwitcher(fmap.get_name(), legend_map, outline_names))
    return fmap


def main():
    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    fmap = build_map()
    fmap.save(str(OUTPUT_PATH))
    size_mb = OUTPUT_PATH.stat().st_size / 1_000_000
    print(f"Saved {OUTPUT_PATH} ({size_mb:.1f} MB)")


if __name__ == "__main__":
    main()
