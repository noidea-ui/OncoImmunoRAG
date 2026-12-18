"""Fixed .1 metadata candidates; no assets or article bodies."""
from pmc_neo_checkray_metadata import main

# Publication roles and NCT labels are external context, not metadata-verified.
FIXTURES=(
    ("PMC10169374","37161377","10.1186/s12885-023-10910-6"),  # ABLATIVE-2 NCT05350722
    ("PMC12335778","40783751","10.1186/s12885-025-14673-0"),  # MIRINAE NCT03756298
)

if __name__=="__main__":
    main(FIXTURES)
