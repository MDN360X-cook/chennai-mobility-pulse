"""
Lossless streaming CSV -> Zstd Parquet converter for CUMTA / MTC datasets.

Reads every CSV block-by-block with PyArrow (low RAM), stores every column
as exact UTF-8 text (zero rounding, zero leading-zero loss, zero type errors),
writes Zstd level-9 Parquet files, and verifies row + column counts for every file.

Original CSV files are NEVER modified or deleted.

Usage (Windows PowerShell):
    & "E:\\C drive\\anaconda3\\python.exe" compress_to_parquet.py
    & "E:\\C drive\\anaconda3\\python.exe" compress_to_parquet.py --only gps
    & "E:\\C drive\\anaconda3\\python.exe" compress_to_parquet.py --only november
"""
import argparse
import csv
import os
import sys
import time
from pathlib import Path

import pyarrow as pa
import pyarrow.csv as pacsv
import pyarrow.parquet as pq

ROOT = Path(__file__).resolve().parent
OUT_ROOT = ROOT / "data_parquet"

TARGETS = {
    "gps": (ROOT / "Gps Dump and All Stops Data", OUT_ROOT / "gps_dump"),
    "november": (ROOT / "November", OUT_ROOT / "november"),
}

BLOCK_SIZE = 32 * 1024 * 1024   # 32 MB streaming chunks (safe on 8-16 GB RAM)
ROW_GROUP_ROWS = 200_000        # good balance of compression ratio & query speed
ZSTD_LEVEL = 9


def read_header(csv_path: Path) -> list[str]:
    with csv_path.open("r", encoding="utf-8-sig", newline="") as f:
        header = next(csv.reader(f))
    return header


def convert_one(csv_path: Path, out_path: Path) -> tuple[int, int, int, float]:
    """Stream one CSV -> Zstd Parquet. Returns (rows, src_bytes, dst_bytes, seconds)."""
    t0 = time.perf_counter()
    src_bytes = csv_path.stat().st_size
    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = out_path.with_suffix(".parquet.tmp")

    header = read_header(csv_path)
    col_types = {col: pa.string() for col in header}

    # Check if there are duplicate/empty header names
    if len(set(header)) != len(header):
        raise ValueError(f"Duplicate column names in {csv_path.name}: {header}")

    read_opts = pacsv.ReadOptions(
        block_size=BLOCK_SIZE,
        encoding="utf8",
        use_threads=True,
    )
    parse_opts = pacsv.ParseOptions(
        delimiter=",",
        quote_char='"',
        double_quote=True,
        newlines_in_values=True,
    )
    convert_opts = pacsv.ConvertOptions(
        column_types=col_types,
        strings_can_be_null=False,
        null_values=[],
    )

    total_rows = 0
    schema = pa.schema([(col, pa.string()) for col in header])

    with pacsv.open_csv(
        str(csv_path),
        read_options=read_opts,
        parse_options=parse_opts,
        convert_options=convert_opts,
    ) as reader:
        if list(reader.schema.names) != header:
            raise ValueError(
                f"Schema mismatch in {csv_path.name}: {reader.schema.names} vs {header}"
            )
        with pq.ParquetWriter(
            str(tmp_path),
            schema=schema,
            compression="zstd",
            compression_level=ZSTD_LEVEL,
            use_dictionary=True,
            write_statistics=True,
        ) as writer:
            buffer_batches: list[pa.RecordBatch] = []
            buffer_rows = 0
            for batch in reader:
                buffer_batches.append(batch)
                buffer_rows += batch.num_rows
                total_rows += batch.num_rows
                if buffer_rows >= ROW_GROUP_ROWS:
                    table = pa.Table.from_batches(buffer_batches, schema=schema)
                    writer.write_table(table, row_group_size=ROW_GROUP_ROWS)
                    buffer_batches.clear()
                    buffer_rows = 0
            if buffer_batches:
                table = pa.Table.from_batches(buffer_batches, schema=schema)
                writer.write_table(table, row_group_size=ROW_GROUP_ROWS)

    # Verify exact row & column match before finalizing output file
    pf = pq.ParquetFile(str(tmp_path))
    dst_rows = pf.metadata.num_rows
    dst_cols = pf.schema_arrow.names
    del pf  # close Windows file handle before os.replace()
    if dst_rows != total_rows:
        raise RuntimeError(f"Row mismatch in {csv_path.name}: csv={total_rows} vs parquet={dst_rows}")
    if dst_cols != header:
        raise RuntimeError(f"Column mismatch in {csv_path.name}: {dst_cols} vs {header}")

    os.replace(tmp_path, out_path)
    dst_bytes = out_path.stat().st_size
    elapsed = time.perf_counter() - t0
    return total_rows, src_bytes, dst_bytes, elapsed


def process_group(name: str, src_dir: Path, dst_dir: Path, skip_existing: bool) -> dict:
    files = sorted(src_dir.glob("*.csv"))
    if not files:
        print(f"[{name}] No CSV files found in {src_dir}")
        return {"rows": 0, "src": 0, "dst": 0, "files": 0}

    print(f"\n=== {name.upper()} ({len(files)} CSV files) -> {dst_dir} ===", flush=True)
    tot_rows = tot_src = tot_dst = 0
    t_start = time.perf_counter()

    for idx, f in enumerate(files, 1):
        out_path = dst_dir / (f.stem + ".parquet")
        if skip_existing and out_path.exists():
            pf = pq.ParquetFile(str(out_path))
            r = pf.metadata.num_rows
            sb = f.stat().st_size
            db = out_path.stat().st_size
            tot_rows += r
            tot_src += sb
            tot_dst += db
            print(
                f"  [{idx:2d}/{len(files)}] SKIP {f.name} (exists: {r:,} rows, {db/1e6:.2f} MB)",
                flush=True,
            )
            continue

        r, sb, db, secs = convert_one(f, out_path)
        tot_rows += r
        tot_src += sb
        tot_dst += db
        ratio = (sb / db) if db else 0
        print(
            f"  [{idx:2d}/{len(files)}] {f.name}: "
            f"{r:,} rows | {sb/1e6:.1f} MB -> {db/1e6:.1f} MB "
            f"({ratio:.1f}x smaller) in {secs:.1f}s",
            flush=True,
        )

    total_secs = time.perf_counter() - t_start
    ratio = (tot_src / tot_dst) if tot_dst else 0
    saved_gb = (tot_src - tot_dst) / (1024 ** 3)
    print(
        f"--- {name.upper()} DONE: {len(files)} files, {tot_rows:,} rows | "
        f"{tot_src/(1024**3):.2f} GB -> {tot_dst/(1024**3):.2f} GB "
        f"({ratio:.1f}x smaller, saved {saved_gb:.2f} GB) in {total_secs:.1f}s ---",
        flush=True,
    )
    return {"rows": tot_rows, "src": tot_src, "dst": tot_dst, "files": len(files)}


def main():
    parser = argparse.ArgumentParser(description="Lossless CSV -> Zstd Parquet converter")
    parser.add_argument("--only", choices=["gps", "november", "all"], default="all")
    parser.add_argument("--skip-existing", action="store_true", help="Resume by skipping already converted files")
    args = parser.parse_args()

    keys = ["gps", "november"] if args.only == "all" else [args.only]
    grand_rows = grand_src = grand_dst = grand_files = 0
    for k in keys:
        src_dir, dst_dir = TARGETS[k]
        res = process_group(k, src_dir, dst_dir, args.skip_existing)
        grand_rows += res["rows"]
        grand_src += res["src"]
        grand_dst += res["dst"]
        grand_files += res["files"]

    if len(keys) > 1:
        ratio = (grand_src / grand_dst) if grand_dst else 0
        saved_gb = (grand_src - grand_dst) / (1024 ** 3)
        print(
            f"\n=== GRAND TOTAL: {grand_files} files, {grand_rows:,} rows | "
            f"{grand_src/(1024**3):.2f} GB -> {grand_dst/(1024**3):.2f} GB "
            f"({ratio:.1f}x smaller, saved {saved_gb:.2f} GB) ===",
            flush=True,
        )
    print("Original CSVs were NOT modified or deleted.", flush=True)


if __name__ == "__main__":
    main()
