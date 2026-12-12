"""Remove the unrelated template held effect from identified placeholders."""

from .item_addition import ITEM_STRIDE, NEW_ITEM_ID, VERIFIED_TEMPLATE
from .rom import RomError


def neutralize(project, entries):
    """Clear effect 24 only for explicitly identified, unchanged placeholders."""
    manager = project.item_addition
    if manager is None or manager.validate():
        raise RomError("Item storage must pass validation before neutralizing placeholders")
    if not isinstance(entries, list) or not entries:
        raise RomError("Expected a nonempty list of placeholder records")
    targets = []
    for entry in entries:
        if (not isinstance(entry, dict) or entry.get("kind") != "items"
                or entry.get("action") != "add" or entry.get("status") != "placeholder"
                or entry.get("placeholder_template") != VERIFIED_TEMPLATE):
            raise RomError("Only explicitly identified template-181 placeholders can be changed")
        ident, fields = entry.get("target_id"), entry.get("fields")
        if (type(ident) is not int or not NEW_ITEM_ID <= ident < NEW_ITEM_ID + manager.new_id_count
                or ident in targets or not isinstance(fields, dict)
                or fields.get("description") != "效果待实现" or fields.get("hold_param") != 0):
            raise RomError("Placeholder identity or expected fields are invalid")
        current = project.adapter.get_record("items", ident)
        if (current["name"] != fields.get("name") or current["description"] != fields["description"]
                or current["price"] != fields.get("price") or current["hold_param"] != 0
                or current["hold_effect"] != 24):
            raise RomError(f"Placeholder {ident} differs from the reviewed original")
        targets.append(ident)
    with project.rom.transaction("Clear unrelated held effect from placeholders"):
        for ident in targets:
            project.rom.write(manager.offset + ident * ITEM_STRIDE + 18, b"\x00")
        errors = [x["message"] for x in project.validate() if x["severity"] == "error"]
        if errors:
            raise RomError("Placeholder update failed validation: " + "; ".join(errors[:3]))
    return targets
