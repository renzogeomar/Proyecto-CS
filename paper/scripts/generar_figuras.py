"""Figuras vectoriales del corte consolidado. Sin inferencias."""

import json
import subprocess
from collections import Counter

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from analizar_resultados import CONFIGS, rows
from consolidar_resultados import PAPER, ROOT, read

plt.rcParams.update(
    {
        "font.size": 8,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "pdf.fonttype": 42,
        "svg.fonttype": "none",
        "axes.labelsize": 8,
        "legend.fontsize": 7,
        "figure.dpi": 150,
        "savefig.dpi": 300,
    }
)
COLORS = ["#0072B2", "#E69F00", "#666666", "#009E73"]
SHORT = ["Qwen 4B", "Qwen 9B", "DS est.", "DS raw"]
FIG = PAPER / "figures"


def save(fig, name):
    fig.tight_layout(pad=0.7)
    for extension in ("pdf", "svg", "png"):
        fig.savefig(FIG / f"{name}.{extension}", bbox_inches="tight")
    plt.close(fig)


def diagram(name, body, landscape=False):
    source = (
        "digraph G { graph [rankdir="
        + ("LR" if landscape else "TB")
        + ', bgcolor="white", pad="0.12", nodesep="0.25", ranksep="0.32"]; node [shape=box, style="rounded,filled", fillcolor="#f1f5f7", fontname="DejaVu Sans", fontsize=10, margin="0.12"]; edge [fontname="DejaVu Sans", fontsize=8, color="#3b5360"];\n'
        + body
        + "\n}"
    )
    path = FIG / f"{name}.dot"
    path.write_text(source)
    for ext in ("pdf", "svg", "png"):
        subprocess.run(
            [
                "dot",
                f"-T{ext}",
                "-Gdpi=300",
                str(path),
                "-o",
                str(FIG / f"{name}.{ext}"),
            ],
            check=True,
        )


def main():
    data = rows()
    p = [r for r in data if r["repetition"] == 1]
    fig, ax = plt.subplots(figsize=(3.45, 2.1))
    values = [
        sum(r["integral_success"] for r in p if r["configuration"] == c)
        for c in CONFIGS
    ]
    bars = ax.bar(
        SHORT,
        np.array(values) / 12 * 100,
        color=COLORS,
        edgecolor="black",
        linewidth=0.5,
    )
    for b, n in zip(bars, values):
        ax.text(
            b.get_x() + b.get_width() / 2, b.get_height() + 3, f"{n}/12", ha="center"
        )
    ax.set(ylim=(0, 115), ylabel="Éxito integral (%)")
    ax.set_yticks([0, 25, 50, 75, 100])
    save(fig, "exito_configuracion")
    fig, ax = plt.subplots(figsize=(3.45, 2.1))
    x = np.arange(4)
    for offset, mode, hatch, color in [
        (-0.19, "single", "", COLORS[0]),
        (0.19, "multi", "//", COLORS[3]),
    ]:
        vals = [
            sum(
                r["integral_success"]
                for r in p
                if r["configuration"] == c and r["mode"] == mode
            )
            / 6
            * 100
            for c in CONFIGS
        ]
        ax.bar(
            x + offset,
            vals,
            0.36,
            label=mode.capitalize(),
            color=color,
            hatch=hatch,
            edgecolor="black",
            linewidth=0.5,
        )
    ax.set_xticks(x, SHORT)
    ax.set(ylim=(0, 120), ylabel="Éxito integral (%)")
    ax.legend(ncol=2, loc="upper right")
    save(fig, "single_multi")
    cases = ["matricula_universitaria", "pedidos_tienda", "citas_clinica"]
    fig, ax = plt.subplots(figsize=(3.45, 2.15))
    a = np.array(
        [
            [
                sum(
                    r["integral_success"]
                    for r in p
                    if r["configuration"] == c
                    and r["case"] == case
                    and r["mode"] == mode
                )
                for case in cases
                for mode in ("single", "multi")
            ]
            for c in CONFIGS
        ]
    )
    ax.imshow(a, vmin=0, vmax=2, cmap="Blues", aspect="auto")
    for i in range(4):
        for j in range(6):
            ax.text(
                j,
                i,
                f"{a[i, j]}/2",
                ha="center",
                va="center",
                color="white" if a[i, j] == 2 else "black",
            )
    ax.set_yticks(range(4), SHORT)
    ax.set_xticks(
        range(6), ["Mat.\nS", "Mat.\nM", "Ped.\nS", "Ped.\nM", "Citas\nS", "Citas\nM"]
    )
    save(fig, "mapa_casos")
    fig, axes = plt.subplots(1, 2, figsize=(7.05, 2.3), sharey=True)
    for ax, mode in zip(axes, ("single", "multi")):
        for i, c in enumerate(CONFIGS):
            for r in p:
                if r["configuration"] != c or r["mode"] != mode:
                    continue
                dx = -0.16 if r["load_state"] == "cold" else 0.16
                ax.scatter(
                    i + dx,
                    r["seconds"],
                    marker="o" if r["integral_success"] else "x",
                    s=24,
                    c=COLORS[0] if dx < 0 else COLORS[1],
                    linewidths=1,
                )
        ax.set_xticks(range(4), SHORT)
        ax.set_title(mode.capitalize())
        ax.grid(axis="y", alpha=0.2)
    axes[0].set_ylabel("Tiempo del diseño (s)")
    from matplotlib.lines import Line2D

    fig.legend(
        handles=[
            Line2D([], [], marker="o", ls="", color=COLORS[0], label="Cold"),
            Line2D([], [], marker="o", ls="", color=COLORS[1], label="Warm"),
            Line2D([], [], marker="x", ls="", color="black", label="Fallo"),
        ],
        loc="upper center",
        ncol=3,
        bbox_to_anchor=(0.5, 1.14),
    )
    save(fig, "latencias_carga")
    fig, ax = plt.subplots(figsize=(3.45, 2.2))
    for i, c in enumerate(CONFIGS):
        vals = [r["seconds"] for r in p if r["configuration"] == c]
        ax.boxplot(
            vals,
            positions=[i],
            widths=0.5,
            medianprops={"color": COLORS[i]},
            showfliers=False,
        )
        for j, r in enumerate([r for r in p if r["configuration"] == c]):
            ax.scatter(
                i + (j % 3 - 1) * 0.07,
                r["seconds"],
                marker="o" if r["integral_success"] else "x",
                color=COLORS[i],
                s=12,
            )
    ax.set_xticks(range(4), SHORT)
    ax.set_ylabel("Tiempo del diseño (s)")
    save(fig, "distribucion_tiempos")
    fig, axes = plt.subplots(2, 2, figsize=(7.05, 3.7))
    for ax, key, label, scale in zip(
        axes.flat,
        ["cpu_after_first", "ram_used_mib", "gpu_percent", "vram_used_mib"],
        [
            "CPU global, desde muestra 2 (%)",
            "RAM global (GiB)",
            "GPU global (%)",
            "VRAM global (GiB)",
        ],
        [1, 1024, 1, 1024],
    ):
        for i, c in enumerate(CONFIGS):
            rs = [r for r in p if r["configuration"] == c]
            ax.scatter(
                [i] * len(rs),
                [r[key + "_max"] / scale for r in rs],
                marker="^",
                s=18,
                facecolors="none",
                edgecolors=COLORS[i],
            )
            ax.scatter(
                [i] * len(rs),
                [r[key + "_mean"] / scale for r in rs],
                marker="o",
                s=10,
                c=COLORS[i],
            )
        ax.set_xticks(range(4), SHORT)
        ax.set_ylabel(label)
        ax.grid(axis="y", alpha=0.2)
    fig.suptitle(
        "Círculos · media por ejecución     Triángulos · pico por ejecución", fontsize=8
    )
    save(fig, "recursos")
    fig, ax = plt.subplots(figsize=(3.45, 2.0))
    classes = [
        "ollama_output_limit",
        "inconsistent_primary_key",
        "missing_attributes_and_dependencies",
    ]
    counts = Counter(r["failure_category"] for r in p)
    ax.barh(
        ["Presupuesto de salida", "Clave inconsistente", "Cobertura incompleta"],
        [counts[c] for c in classes],
        color=[COLORS[2], COLORS[1], COLORS[3]],
    )
    ax.set_xlabel("Ejecuciones fallidas (R1)")
    ax.invert_yaxis()
    save(fig, "fallos")
    fig, axes = plt.subplots(1, 2, figsize=(7.05, 2.15))
    for ax, key, label in zip(
        axes,
        ["load_seconds", "output_tokens"],
        ["Carga acumulada (s)", "Tokens de salida acumulados"],
    ):
        for i, c in enumerate(CONFIGS):
            for r in p:
                if r["configuration"] == c:
                    dx = -0.15 if r["load_state"] == "cold" else 0.15
                    ax.scatter(
                        i + dx,
                        r[key],
                        c=COLORS[0] if dx < 0 else COLORS[1],
                        s=15,
                        marker="o" if r["integral_success"] else "x",
                    )
        ax.set_xticks(range(4), SHORT)
        ax.set_ylabel(label)
    save(fig, "carga_tokens")
    diagram(
        "arquitectura",
        """req [label="Requisitos en lenguaje natural"];
 single [label="Single · una respuesta\\nAtributos, DF, tablas y diccionario", fillcolor="#dcecf5"];
 analyst [label="Multi · analista\\nAtributos, DF y entidades", fillcolor="#dcecf5"];
 synth [label="Síntesis 3FN determinista"];
 audit [label="Auditoría formal\\nClaves · 3FN · preservación · chase"];
 dict [label="Multi · diccionario y codificador\\nDefiniciones y tipos", fillcolor="#dcecf5"];
 sql [label="Compilador DDL determinista"];
 pg [label="PostgreSQL\\nEsquema transitorio y rollback"];
 req -> single; req -> analyst; analyst -> synth; synth -> audit; single -> audit;
 audit -> dict [label="Multi"]; dict -> sql; audit -> sql [label="Single"]; sql -> pg;""",
    )
    # Diagrama principal dimensionado a una columna para mantener texto legible.
    fig, ax = plt.subplots(figsize=(3.45, 2.8))
    ax.set(xlim=(0, 1), ylim=(0, 1))
    ax.axis("off")

    def box(x, y, text, blue=False):
        ax.text(
            x,
            y,
            text,
            ha="center",
            va="center",
            fontsize=8,
            bbox={
                "boxstyle": "round,pad=.4",
                "facecolor": "#dcecf5" if blue else "#f1f5f7",
                "edgecolor": "#3b5360",
                "linewidth": 0.7,
            },
        )

    def arrow(start, end):
        ax.annotate(
            "",
            xy=end,
            xytext=start,
            arrowprops={"arrowstyle": "->", "lw": 0.8, "color": "#3b5360"},
        )

    box(0.5, 0.94, "Requisitos")
    box(0.24, 0.74, "Single\nDiseño completo", True)
    box(0.76, 0.74, "Multi\nAnalista", True)
    box(0.24, 0.49, "Auditoría formal")
    box(0.76, 0.49, "Síntesis 3FN\ny auditoría")
    box(0.76, 0.27, "Diccionario\ny codificador", True)
    box(0.5, 0.06, "Compilador DDL → PostgreSQL")
    for start, end in [
        ((0.43, 0.88), (0.24, 0.83)),
        ((0.57, 0.88), (0.76, 0.83)),
        ((0.24, 0.65), (0.24, 0.55)),
        ((0.76, 0.65), (0.76, 0.58)),
        ((0.76, 0.40), (0.76, 0.36)),
        ((0.76, 0.18), (0.62, 0.11)),
        ((0.24, 0.43), (0.35, 0.11)),
    ]:
        arrow(start, end)
    save(fig, "arquitectura")
    diagram(
        "validacion_formal",
        """a [label="Atributos y DF inferidas"];
 b [label="Cubierta mínima\\nReducción y eliminación de redundancias"];
 c [label="Relaciones por determinante\\nEliminar contenidas · añadir clave si falta"];
 d [label="Proyección exacta por tabla\\nClaves candidatas y 3FN"];
 e [label="Cobertura y preservación por cierres"];
 f [label="Chase de DF\\nFila distinguida / punto fijo / límite"];
 a -> b -> c -> d -> e -> f;""",
    )
    diagram(
        "protocolo",
        """a [label="Plan rotado\\nModelo · perfil · caso · modo · carga"];
 b [label="Verificar revisión y digests\\nLiberar modelos residentes"];
 c [label="Cold\\nSin residentes"];
 d [label="Warm\\nPrecarga de 8 tokens y contexto verificado"];
 e [label="Monitor global a ~1 Hz\\nEjecutar un diseño y validar DDL"];
 f [label="Conservar JSON, CSV y trazas\\nEstado recorded / incomplete"];
 g [label="Corte fijo\\n48 principales + 20 complementarias"];
 a -> b; b -> c; b -> d; c -> e; d -> e; e -> f -> g;""",
    )
    chosen = next(
        r
        for r in p
        if r["configuration"] == "qwen4b"
        and r["case"] == "matricula_universitaria"
        and r["mode"] == "multi"
        and r["load_state"] == "cold"
    )
    artifact = read(ROOT / chosen["evidence"])["run"]["artifact"]
    nodes = []
    for t in artifact["tables"]:
        fields = (
            "\\l".join(
                c + (" [PK]" if c in t["primary_key"] else "") for c in t["columns"]
            )
            + "\\l"
        )
        nodes.append(f'"{t["name"]}" [shape=record,label="{{{t["name"]}|{fields}}}"];')
    for fk in artifact["foreign_keys"]:
        nodes.append(
            f'"{fk["source_table"]}" -> "{fk["target_table"]}" [label="{", ".join(fk["columns"])}"];'
        )
    diagram("er_matricula", "\n".join(nodes))
    (PAPER / "supplementary/er_fuente.json").write_text(
        json.dumps(
            {
                "run_id": chosen["run_id"],
                "evidence": chosen["evidence"],
                "tables": artifact["tables"],
                "foreign_keys": artifact["foreign_keys"],
            },
            indent=2,
        )
        + "\n"
    )
    (PAPER / "supplementary/ejemplo_matricula.sql").write_text(artifact["ddl"])
    print("12 figuras, formatos PDF/SVG/PNG")


if __name__ == "__main__":
    main()
