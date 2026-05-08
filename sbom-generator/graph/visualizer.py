import networkx as nx
import matplotlib
matplotlib.use("Agg")  # Non-interactive backend for Docker
import matplotlib.pyplot as plt
import matplotlib.patches as mpatches
from models import Package

def build_graph(packages: list[Package]) -> nx.DiGraph:
    """Build a directed dependency graph from a list of packages."""
    G = nx.DiGraph()
    for pkg in packages:
        label = f"{pkg.name}\n{pkg.version}"
        G.add_node(pkg.name, label=label, ecosystem=pkg.ecosystem, is_direct=pkg.is_direct)
        for dep_name in pkg.dependencies:
            G.add_node(dep_name)
            G.add_edge(pkg.name, dep_name)
    return G

def visualize_graph(packages: list[Package], output_path: str = "dependency_graph.pdf"):
    """Render the dependency graph and save as PDF or HTML."""
    G = build_graph(packages)

    if len(G.nodes) == 0:
        print("No dependencies to visualize.")
        return

    plt.figure(figsize=(18, 12))

    # Layout
    try:
        pos = nx.nx_agraph.graphviz_layout(G, prog="dot")
    except Exception:
        pos = nx.spring_layout(G, k=2, seed=42)

    # Color nodes by type
    node_colors = []
    for node in G.nodes:
        data = G.nodes[node]
        if data.get("is_direct", False):
            node_colors.append("#4CAF50")   # green = direct
        elif data.get("ecosystem") == "maven":
            node_colors.append("#2196F3")   # blue = java transitive
        else:
            node_colors.append("#FF9800")   # orange = python transitive

    labels = {n: G.nodes[n].get("label", n) for n in G.nodes}

    nx.draw_networkx_nodes(G, pos, node_color=node_colors, node_size=1800, alpha=0.9)
    nx.draw_networkx_labels(G, pos, labels=labels, font_size=7, font_color="white", font_weight="bold")
    nx.draw_networkx_edges(G, pos, arrows=True, arrowsize=15,
                           edge_color="#555555", width=1.5,
                           connectionstyle="arc3,rad=0.1")

    # Legend
    legend = [
        mpatches.Patch(color="#4CAF50", label="Direct Dependency"),
        mpatches.Patch(color="#FF9800", label="Python Transitive"),
        mpatches.Patch(color="#2196F3", label="Java Transitive"),
    ]
    plt.legend(handles=legend, loc="upper left", fontsize=9)
    plt.title("Dependency Graph", fontsize=16, fontweight="bold")
    plt.axis("off")
    plt.tight_layout()

    if output_path.endswith(".html"):
        # Save interactive HTML via matplotlib (basic)
        html_path = output_path
        plt.savefig(html_path.replace(".html", ".pdf"), format="pdf", bbox_inches="tight")
        print(f"Graph saved as PDF (HTML not supported in basic mode): {html_path.replace('.html', '.pdf')}")
    else:
        plt.savefig(output_path, format="pdf", bbox_inches="tight")
        print(f"Dependency graph saved to: {output_path}")

    plt.close()