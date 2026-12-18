"""Attribute only quantities that the confirmed original links to an equipment line."""

from collections import Counter, defaultdict

from sqlalchemy import text


def item_name(value):
    return " ".join(value.casefold().split()) if isinstance(value, str) else ""


def breakdown(row, verified_regions):
    total = row["quantity"]
    result = {
        "item": row["description"], "total_quantity": total, "unit": row["quantity_unit"],
        "verified_target_quantity": None, "outside_quantity": None, "unallocated_quantity": total,
        "by_region": {}, "destinations": [], "source_url": row["source_url"], "document_hash": row["digest"],
    }
    has_total = type(total) is int and total > 0
    name = item_name(row["description"])
    # A consignee label cannot be applied to two similarly named lines in the same original.
    items = [item for item in row["findings"].get("items", []) if item_name(item.get("description")) == name]
    if not name or len(items) != 1:
        return result
    if items[0].get("evidence_url") and items[0].get("evidence_digest"):
        result.update(source_url=items[0]["evidence_url"], document_hash=items[0]["evidence_digest"])
    by_region = Counter()
    outside = 0
    accounted = 0
    seen = set()
    destinations = []
    for destination in row["findings"].get("destinations", []):
        quantity = destination.get("quantity")
        if (item_name(destination.get("item_description")) != name or type(quantity) is not int or quantity < 1
                or destination.get("quantity_kind") == "service_equipment"):
            continue
        if destination.get("quantity_unit") and item_name(destination["quantity_unit"]) != item_name(row["quantity_unit"]):
            continue
        address, location = destination.get("address"), destination.get("location")
        if not address or not location:
            continue
        identity = (location, tuple(destination.get("table_bounds") or ()), destination.get("row"), item_name(address), quantity)
        if identity in seen:
            continue
        seen.add(identity)
        geography = destination.get("geography") or {}
        region = geography.get("region_key")
        classification = "unknown"
        if geography.get("status") == "verified" and region in verified_regions:
            by_region[region] += quantity
            accounted += quantity
            classification = "target"
        elif geography.get("status") == "outside":
            outside += quantity
            accounted += quantity
            classification = "outside"
        destinations.append({
            "address": address, "consignee": destination.get("consignee_name"), "location": location,
            "quantity": quantity, "region_key": region if classification == "target" else None,
            "geography": classification,
        })
    if not destinations or (has_total and sum(destination["quantity"] for destination in destinations) > total):
        return result
    result.update(verified_target_quantity=sum(by_region.values()), outside_quantity=outside,
                  unallocated_quantity=total-accounted if has_total else None,
                  by_region=dict(by_region), destinations=destinations)
    return result


def regional_quantities_by_tender(connection, tender_ids):
    """Use the same equipment/region pairs for evidence, register and both exports."""
    result = defaultdict(list)
    if not tender_ids:
        return result
    rows = connection.execute(text("""
        SELECT i.tender_id,i.category_key,i.description,i.quantity,i.quantity_unit,f.digest,d.source_url,
            jsonb_build_object('items',coalesce(f.findings->'items','[]'::jsonb),
                'destinations',coalesce(f.findings->'destinations','[]'::jsonb)) AS findings,
            matched.regions
        FROM tender_items i JOIN document_files f ON f.digest=split_part(i.item_key,':',2)
        JOIN LATERAL (SELECT source_url FROM tender_documents d WHERE d.tender_id=i.tender_id AND d.digest=f.digest
                      ORDER BY (d.provenance='official_retrieval') DESC,d.imported_at,d.id LIMIT 1) d ON true
        LEFT JOIN (
            SELECT tender_id,category_key,array_agg(region_key) AS regions
            FROM verified_equipment_destinations WHERE tender_id=ANY(:ids) GROUP BY tender_id,category_key
        ) matched USING (tender_id,category_key)
        WHERE i.tender_id=ANY(:ids) AND i.classification='confirmed' AND i.item_key LIKE 'doc:%'
          AND (NOT (f.findings ? 'matched_purchase_specifications') OR matched.regions IS NOT NULL)
        ORDER BY i.id
    """), {"ids": tender_ids}).mappings()
    for row in rows:
        item = breakdown(row, set(row["regions"] or ()))
        item["category_key"] = row["category_key"]
        result[row["tender_id"]].append(item)
    return result


def read_regional_quantities(connection, tender_id):
    return regional_quantities_by_tender(connection, [tender_id])[tender_id]
