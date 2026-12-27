"""Exercise the optional native readers and real local vectors on invented text only."""

from pathlib import Path
from tempfile import TemporaryDirectory

import pyarrow as pa
from pyarrow.parquet import write_table

from morning_read.config import load_settings
from morning_read.discovery.build import FILES, verify
from morning_read.discovery.rank import Index, build_index
from morning_read.discovery.sources import source_rows


def main() -> None:
    folder = load_settings().data / "licensed" / "discovery"
    for name in ("tokenizer.json", "model.safetensors"):
        verify(folder / name, FILES[name][1])
    with TemporaryDirectory(dir=folder) as temp:
        directory = Path(temp)
        titles = ["Orchard worker", "Mechanic"]
        tasks = ["Harvest apples", "Repair engines"]
        write_table(pa.table({"job_title": titles, "description": tasks}), directory / "roles.bin")
        rows = source_rows(directory, ("roles",))
        target = directory / "example.sqlite"
        build_index(folder, rows, target)
        rankings = Index(target).compare("Harvest apples", ("roles",))
        for method in ("bm25", "semantic", "hybrid"):
            assert rankings[method][0].title == titles[0], method
        print("Native Parquet and all three retrieval methods passed on invented text.")


if __name__ == "__main__":
    main()
