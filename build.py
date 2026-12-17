"""Render the static dashboard and portable Power BI project from aggregates."""

from pathlib import Path
import json, hashlib
import pandas as pd

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "outputs"
PB = ROOT / "powerbi"
BASE = "https://developer.microsoft.com/json-schemas/fabric/item/"


def write(path, schema, **obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    if schema:
        obj = {"$schema": BASE + schema + "/schema.json", **obj}
    path.write_text(
        json.dumps(obj, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )


def code(x):
    return hashlib.sha1(x.encode()).hexdigest()[:20]


def model_table(name, df, measures):
    cols = []
    typ = []
    for k in df:
        num = pd.api.types.is_numeric_dtype(df[k])
        cols.append(
            dict(
                name=k,
                dataType="int64" if num else "string",
                sourceColumn=k,
                summarizeBy="none",
            )
        )
        typ.append(k + (" = Int64.Type" if num else " = text"))

    def m(x):
        return str(x) if isinstance(x, int) else '"' + str(x).replace('"', '""') + '"'

    vals = [
        "{" + ", ".join(m(x) for x in row) + "}"
        for row in df.itertuples(index=False, name=None)
    ]
    expr = "#table(type table [" + ", ".join(typ) + "], {\n" + ",\n".join(vals) + "\n})"
    return dict(
        name=name,
        columns=cols,
        partitions=[
            dict(
                name=name,
                mode="import",
                source={"type": "m", "expression": expr.splitlines()},
            )
        ],
        measures=[
            dict(name=k, expression=v, formatString="0.00%" if "DIVIDE" in v else "#,0")
            for k, v in measures.items()
        ],
    )


def generate():
    f = pd.read_csv(OUT / "funnel.csv")
    c = pd.read_csv(OUT / "cohorts.csv")
    q = json.loads((OUT / "audit.json").read_text())
    payload = json.dumps(
        dict(f=f.to_dict("records"), c=c.to_dict("records"), q=q)
    ).replace("<", r"\u003c")
    (ROOT / "dashboard.html").write_text(
        (ROOT / "dashboard.template.html")
        .read_text(encoding="utf-8")
        .replace("__DATA__", payload),
        encoding="utf-8",
    )
    fm = {
        "Sessions": "SUM(Funnel[visits])",
        "Product views": "SUM(Funnel[views])",
        "Cart sessions": "SUM(Funnel[carts])",
        "Checkout sessions": "SUM(Funnel[checkouts])",
        "Full path": "SUM(Funnel[completions])",
        "Purchasing sessions": "SUM(Funnel[purchases])",
        "Session conversion": "DIVIDE([Purchasing sessions],[Sessions])",
        "View to cart": "DIVIDE([Cart sessions],[Product views])",
        "Cart to checkout": "DIVIDE([Checkout sessions],[Cart sessions])",
        "Checkout to purchase": "DIVIDE([Full path],[Checkout sessions])",
        "View to purchase": "DIVIDE([Full path],[Product views])",
    }
    cm = {
        "Eligible buyers": "IF(HASONEVALUE(Cohorts[age]), SUM(Cohorts[buyers]))",
        "Return rate": "DIVIDE(SUM(Cohorts[visitors]),[Eligible buyers])",
        "Repeat order rate": "DIVIDE(SUM(Cohorts[repeaters]),[Eligible buyers])",
    }
    md = PB / "Store.SemanticModel"
    rep = PB / "Store.Report"
    rd = rep / "definition"
    write(
        PB / "Store.pbip",
        None,
        **{
            "$schema": BASE.replace("item/", "")
            + "pbip/pbipProperties/1.0.0/schema.json"
        },
        version="1.0",
        artifacts=[{"report": {"path": "Store.Report"}}],
        settings={"enableAutoRecovery": True}
    )
    write(
        md / "definition.pbism",
        "semanticModel/definitionProperties/1.0.0",
        version="1.0",
        settings={},
    )
    write(
        md / "model.bim",
        None,
        name="Store",
        compatibilityLevel=1601,
        model={
            "culture": "en-US",
            "defaultPowerBIDataSourceVersion": "powerBI_V3",
            "tables": [model_table("Funnel", f, fm), model_table("Cohorts", c, cm)],
        },
    )
    write(
        rep / "definition.pbir",
        "report/definitionProperties/2.0.0",
        version="4.0",
        datasetReference={"byPath": {"path": "../Store.SemanticModel"}},
    )
    write(
        rd / "version.json", "report/definition/versionMetadata/1.0.0", version="2.0.0"
    )
    write(
        rd / "report.json",
        "report/definition/report/2.0.0",
        themeCollection={
            "baseTheme": {
                "name": "CY24SU10",
                "reportVersionAtImport": "5.59",
                "type": "SharedResources",
            }
        },
    )
    names = ["Overview", "Conversion funnel", "Weekly retention"]
    write(
        rd / "pages/pages.json",
        "report/definition/pagesMetadata/1.0.0",
        pageOrder=list(map(code, names)),
        activePageName=code(names[0]),
    )
    for index, name in enumerate(names):
        page = rd / "pages" / code(name)
        write(
            page / "page.json",
            "report/definition/page/2.0.0",
            name=code(name),
            displayName=name,
            displayOption="FitToPage",
            width=1280,
            height=720,
        )
        entity = "Cohorts" if index == 2 else "Funnel"

        def field(k):
            kind = "Column" if k in (list(c) if index == 2 else list(f)) else "Measure"
            return {
                kind: {"Expression": {"SourceRef": {"Entity": entity}}, "Property": k}
            }

        def visual(title, kind, loc, **roles):
            def project(k):
                return {
                    "field": field(k),
                    "queryRef": entity + "." + k,
                    "nativeQueryRef": k,
                }

            state = {
                key: {"projections": [project(k) for k in items]}
                for key, items in roles.items()
            }
            query = {"queryState": state}
            if index == 2 and "Category" in roles:
                query["sortDefinition"] = {
                    "sort": [
                        {"field": field(roles["Category"][0]), "direction": "Ascending"}
                    ]
                }

            def literal(v):
                return {"expr": {"Literal": {"Value": v}}}

            properties = {"show": literal("true"), "text": literal("'" + title + "'")}
            obj = {
                "visualType": kind,
                "query": query,
                "visualContainerObjects": {"title": [{"properties": properties}]},
            }
            x, y, w, h = loc
            uid = code(name + title)
            write(
                page / "visuals" / uid / "visual.json",
                "report/definition/visualContainer/2.1.0",
                name=uid,
                position=dict(x=x, y=y, width=w, height=h, z=y + x, tabOrder=y + x),
                visual=obj,
            )

        if index < 2:
            for i, col in enumerate(["device", "channel", "audience"]):
                visual(
                    ["Device", "Acquisition source", "Customer group"][i],
                    "slicer",
                    (20 + 416 * i, 14, 402, 144),
                    Values=[col],
                )
        if index == 0:
            for j, label in enumerate(
                [
                    "Sessions",
                    "Purchasing sessions",
                    "Session conversion",
                    "View to purchase",
                ]
            ):
                visual(label, "card", (20 + 312 * j, 172, 302, 130), Values=[label])
            visual(
                "Purchase rate by device",
                "clusteredBarChart",
                (20, 320, 465, 375),
                Category=["device"],
                Y=["Session conversion"],
            )
            visual(
                "Acquisition performance",
                "tableEx",
                (500, 320, 755, 375),
                Values=[
                    "channel",
                    "Sessions",
                    "Purchasing sessions",
                    "Session conversion",
                ],
            )
        elif index == 1:
            visual(
                "Ordered session counts by customer group",
                "clusteredBarChart",
                (20, 170, 655, 310),
                Category=["audience"],
                Y=["Product views", "Cart sessions", "Checkout sessions", "Full path"],
            )
            visual(
                "Progression between steps",
                "clusteredColumnChart",
                (692, 170, 560, 310),
                Category=["device"],
                Y=["View to cart", "Cart to checkout", "Checkout to purchase"],
            )
            visual(
                "Session counts and completion rate",
                "tableEx",
                (20, 496, 1234, 204),
                Values=[
                    "device",
                    "Product views",
                    "Cart sessions",
                    "Checkout sessions",
                    "Full path",
                    "View to purchase",
                ],
            )
        else:
            visual(
                "Return rate by week after purchase",
                "clusteredColumnChart",
                (20, 16, 615, 286),
                Category=["age"],
                Y=["Return rate"],
            )
            visual(
                "Repeat order rate by week after purchase",
                "clusteredColumnChart",
                (650, 16, 610, 286),
                Category=["age"],
                Y=["Repeat order rate"],
            )
            visual("Week after purchase", "slicer", (20, 320, 220, 370), Values=["age"])
            visual(
                "Complete cohorts only  |  Age in weeks",
                "tableEx",
                (254, 320, 996, 370),
                Values=[
                    "cohort",
                    "age",
                    "Eligible buyers",
                    "Return rate",
                    "Repeat order rate",
                ],
            )


if __name__ == "__main__":
    generate()
