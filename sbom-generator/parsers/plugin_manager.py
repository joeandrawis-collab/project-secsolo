from parsers.python_parser import PythonParser
from parsers.java_parser import JavaParser


class PluginManager:
    def __init__(self):
        self.parsers = [
            PythonParser(),
            JavaParser(),
        ]

    def run(self, directory: str):
        results = []
        for parser in self.parsers:
            try:
                if parser.detect(directory):
                    print(f"[info] Detected ecosystem: {parser.name}")
                    output = parser.parse(directory)
                    # Support both (packages, error) tuple and plain list
                    if isinstance(output, tuple):
                        packages, error = output
                        if error:
                            print(f"[warn] Parser '{parser.name}' error: {error}")
                        elif packages:
                            results.extend(packages)
                    elif isinstance(output, list):
                        results.extend(output)
                else:
                    print(f"[info] Ecosystem not detected: {parser.name}")
            except Exception as e:
                print(f"[warn] Parser '{parser.name}' crashed: {e}")

        if not results:
            print("[warn] No supported ecosystems detected in this directory.")

        return results


def detect_and_parse(directory: str):
    return PluginManager().run(directory)