METHODS = {
    "frequency-counts": {
        "method_id": "frequency-counts", "version": "1.0", "tool": "summarize_table",
        "theory": "Empirical counts of categorical observations. Each eligible row contributes one count.",
        "references": ["https://stat.ethz.ch/R-manual/R-devel/library/base/html/table.html",
                       "https://stat.ethz.ch/R-manual/R-devel/library/graphics/html/barplot.html"],
        "inputs": "A complete CSV with one uniquely named categorical column.",
        "assumptions": "Rows are the units counted. Missing values are reported separately.",
        "limitations": "Rows are claims in this workflow; counts do not estimate a population or evidence quality.",
        "validation": "Reviewed Phase 6 literature fixture with independently counted evidence levels.",
        "metrics": ["Exact category counts", "missing count", "conservation of rows"],
    },
    "snapshot-integrity": {
        "method_id": "snapshot-integrity", "version": "1.0", "tool": "validate_dataset",
        "theory": "Match a recorded SHA-256 digest to the saved bytes and compare stored record counts.",
        "references": ["https://csrc.nist.gov/pubs/fips/180-4/upd1/final"],
        "inputs": "Immutable dataset snapshot and recorded SHA-256.",
        "assumptions": "The recorded digest comes from the checked snapshot.",
        "limitations": "Integrity by itself does not verify correctness or completeness of submitted research data.",
        "validation": "Versioned and tampered data fixture in Phase 6 catalogue tests.",
        "metrics": ["Exact digest agreement", "record counts"],
    },
}
