from graph.visualizer import build_graph, visualize_graph


def build_and_visualize(packages, output_path="output/dependency_graph"):
    visualize_graph(packages, output_path=output_path + ".pdf")