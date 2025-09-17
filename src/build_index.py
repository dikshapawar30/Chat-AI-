import argparse
import os

from src.utils import add_file_to_index

def main(data_dir: str | None, file: str | None):
    if file:
        abs_file = os.path.abspath(file)
        print(f"[INFO] Indexing single file: {abs_file}")
        chunks = add_file_to_index(abs_file)
        print(f"[INFO] Ingested {chunks} chunks from {file}")
    elif data_dir:
        print(f"[INFO] Indexing all files in: {data_dir}")
        total_chunks = 0
        for fname in os.listdir(data_dir):
            path = os.path.join(data_dir, fname)
            if os.path.isfile(path):
                try:
                    chunks = add_file_to_index(path)
                    total_chunks += chunks
                    print(f" - {fname}: {chunks} chunks")
                except Exception as e:
                    print(f"[WARN] Skipping {fname}: {e}")
        print(f"[INFO] Ingested total {total_chunks} chunks from folder {data_dir}")
    else:
        raise SystemExit("[ERROR] Provide either --data_dir or --file")

if __name__ == "__main__":
    p = argparse.ArgumentParser(description="Build/refresh the local Chroma index.")
    group = p.add_mutually_exclusive_group(required=True)
    group.add_argument("--data_dir", help="Folder containing files (.txt/.pdf/.docx/.csv/.xlsx)")
    group.add_argument("--file", help="Single file to ingest (.txt/.pdf/.docx/.csv/.xlsx)")
    args = p.parse_args()

    main(data_dir=args.data_dir, file=args.file)
