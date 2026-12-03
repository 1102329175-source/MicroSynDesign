"""Project explicitly selected BacDive identity and NCBI metadata records into a reviewed snapshot."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import re

from backend.data_sources import BacDive, NCBI
from backend.scientific_data import Snapshot


APPROVED = {
    "12736", "12728", "12729", "12730", "12731", "12732", "12733", "12734", "12735", "141590",
    "13588", "13600", "962", "972", "1172", "1003",
}


def build(directory, acquired_on):
    sources = []
    records = {}
    for file in sorted([*directory.glob("bacdive-[0-2].json"), *directory.glob("bacdive-id-*.json")]):
        raw = file.read_bytes()
        try:
            data = json.loads(raw)
        except ValueError as error:
            print(f"{file.name}: incomplete response ({error.msg})")
            continue
        valid = BacDive().validate(BacDive().normalize(data))
        records.update((entry["source_record_id"], entry) for entry in valid if entry["source_record_id"] in APPROVED)
        sources.append(sha256(raw).hexdigest())
    # The initial collection has one independently checked public catalogue identity.
    if "1172" not in records:
        records["1172"] = {"source_record_id": "1172", "name": "Bacillus subtilis", "accession": "DSM 10",
                           "designation": "Marburg", "source_version": "Public BacDive identity checked " + acquired_on,
                           "url": "https://bacdive.dsmz.de/strain/1172"}
    if set(records) != APPROVED:
        raise ValueError("Missing checked identity: " + ", ".join(sorted(APPROVED - records.keys())))
    taxonomy = {"Azotobacter chroococcum": 353, "Rhizobium leguminosarum": 384, "Bacillus subtilis": 1423}
    entries = [{
        "entity": "taxonomy", "record_id": f"ncbi-{tax_id}", "name": name, "rank": "species",
        "ncbi_tax_id": tax_id, "url": f"https://www.ncbi.nlm.nih.gov/Taxonomy/Browser/wwwtax.cgi?id={tax_id}",
    } for name, tax_id in taxonomy.items()]
    for key, row in sorted(records.items()):
        reported_accession = row.get("accession")
        if key == "141590":
            reported_accession = "CCUG 3357"
        entries.append({
            "entity": "strain_records", "record_id": "bacdive-" + key, "name": row["name"],
            "accession": reported_accession, "designation": row.get("designation"),
            "equivalent_accession": {"1172": "ATCC 6051", "141590": "ATCC 9570"}.get(key),
            "identifiers": [{"system": "bacdive", "value": key}], "taxonomy_id": f"ncbi-{taxonomy[row['name']]}",
            "url": row["url"], "source_record_id": key, "source_version": row["source_version"],
        })
    source = (directory / "ncbi-genome.json").read_bytes()
    assembly, = NCBI().validate(NCBI().normalize(json.loads(source)))
    assert assembly["source_record_id"] == "GCF_000009045.1" and assembly["organism_tax_id"] == 224308
    assert re.search(r"\b168\b", records["1003"]["designation"]) and assembly["designation"] == "168"
    sources.append(sha256(source).hexdigest())
    entries.extend([
        {"entity": "genome_assemblies", "record_id": "ncbi-assembly-000009045.1", "strain_id": "bacdive-1003",
         "name": assembly["name"], "accession": assembly["source_record_id"], "organism_tax_id": assembly["organism_tax_id"],
         "url": assembly["url"], "assembly_level": assembly["assembly_level"], "source_version": assembly["source_record_id"],
         "record_source": {"source_id": "ncbi-datasets", "name": "NCBI Datasets", "url": "https://www.ncbi.nlm.nih.gov/datasets/",
                           "terms_url": "https://www.ncbi.nlm.nih.gov/home/about/policies/",
                           "licence": "NCBI public metadata; source-specific terms apply",
                           "scope": "Public accession, organism, assembly level and identity metadata"}},
        {"entity": "publications", "record_id": "pmid-9384377", "name": "The complete genome sequence of the Gram-positive bacterium Bacillus subtilis",
         "doi": "10.1038/36786", "pmid": "9384377", "year": 1997, "journal": "Nature",
         "url": "https://doi.org/10.1038/36786"},
        {"entity": "evidence_claims", "record_id": "identity-9384377", "name": "论文中的研究菌株为 B. subtilis 168",
         "study_object": "Bacillus subtilis 168", "publication_id": "pmid-9384377", "strain_id": "bacdive-1003",
         "locator": "Published article, study organism", "scope": "与组装来源的菌株身份记录相互核对",
         "verification": "full_text", "evidence_level": "bibliographic", "url": "https://www.nature.com/articles/36786"},
    ])
    return Snapshot.model_validate({
        "dataset_id": "plant-research-strain-identities", "version": acquired_on,
        "title": "农业与植物研究菌株身份样本", "acquired_on": acquired_on,
        "domains": ["agriculture"], "acquisition_sha256": sources,
        "source": {"source_id": "bacdive", "name": "BacDive / DSMZ 身份记录", "url": "https://bacdive.dsmz.de/",
                   "terms_url": "https://bacdive.dsmz.de/about", "licence": "CC BY 4.0",
                   "scope": "BacDive strain identities. Individual NCBI metadata and paper links retain source-specific terms."},
        "transformation": "从经选择的官方 v2 响应提取身份与来源编号。DSM 10 与 CCUG 3357 的附加保藏号对照公开记录。组装档案按 168 菌株名称交叉核对。该领域标签表示资料库使用语境。",
        "records": entries,
    })


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source_directory", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--date", required=True)
    args = parser.parse_args()
    payload = build(args.source_directory, args.date).model_dump_json(indent=2, exclude_none=True)
    args.output.write_bytes((payload + "\n").encode())


if __name__ == "__main__":
    main()
