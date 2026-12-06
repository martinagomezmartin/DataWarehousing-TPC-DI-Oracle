import xml.etree.ElementTree as ElementTree
from pathlib import Path


TPCDI_NAMESPACE = "http://www.tpc.org/tpc-di"
ACTION_TAG = f"{{{TPCDI_NAMESPACE}}}Action"

PHONE_PARTS = ("C_CTRY_CODE", "C_AREA_CODE", "C_LOCAL", "C_EXT")

# Each field is (staging column, location relative to its XML element).
# "@Name" is an attribute, "A/B" is a nested element.
ACTION_FIELDS = (
    ("ACTIONTYPE", "@ActionType"),
    ("ACTIONTS", "@ActionTS"),
)

CUSTOMER_FIELDS = (
    ("C_ID", "@C_ID"),
    ("C_TAX_ID", "@C_TAX_ID"),
    ("C_GNDR", "@C_GNDR"),
    ("C_TIER", "@C_TIER"),
    ("C_DOB", "@C_DOB"),
    ("C_L_NAME", "Name/C_L_NAME"),
    ("C_F_NAME", "Name/C_F_NAME"),
    ("C_M_NAME", "Name/C_M_NAME"),
    ("C_ADLINE1", "Address/C_ADLINE1"),
    ("C_ADLINE2", "Address/C_ADLINE2"),
    ("C_ZIPCODE", "Address/C_ZIPCODE"),
    ("C_CITY", "Address/C_CITY"),
    ("C_STATE_PROV", "Address/C_STATE_PROV"),
    ("C_CTRY", "Address/C_CTRY"),
    ("C_PRIM_EMAIL", "ContactInfo/C_PRIM_EMAIL"),
    ("C_ALT_EMAIL", "ContactInfo/C_ALT_EMAIL"),
    *(
        (f"C_PHONE_{number}_{part[2:]}", f"ContactInfo/C_PHONE_{number}/{part}")
        for number in (1, 2, 3)
        for part in PHONE_PARTS
    ),
    ("C_LCL_TX_ID", "TaxInfo/C_LCL_TX_ID"),
    ("C_NAT_TX_ID", "TaxInfo/C_NAT_TX_ID"),
)

ACCOUNT_FIELDS = (
    ("CA_ID", "@CA_ID"),
    ("CA_TAX_ST", "@CA_TAX_ST"),
    ("CA_B_ID", "CA_B_ID"),
    ("CA_NAME", "CA_NAME"),
)

# PRESENT_FIELDS lists the customer/account columns that exist in the XML.
# Oracle stores '' as NULL, so without it an omitted field ("keep the current
# value" in updates) could not be told apart from an empty element ("set to
# NULL"), see clauses 4.5.1.2 and 4.5.4.2.
CUSTOMER_MGMT_COLUMNS = tuple(
    column for column, _ in ACTION_FIELDS + CUSTOMER_FIELDS + ACCOUNT_FIELDS
) + ("PRESENT_FIELDS",)


def _read_field(element, location):
    """Return (present, value) for one attribute or nested element."""
    parent_path, _, leaf = location.rpartition("/")
    if parent_path:
        element = element.find(parent_path)
        if element is None:
            return False, None

    if leaf.startswith("@"):
        value = element.get(leaf[1:])
        present = value is not None
    else:
        child = element.find(leaf)
        if child is None:
            return False, None
        value = child.text
        present = True

    return present, None if value == "" else value


def _read_fields(element, fields, present_fields):
    values = []
    for column, location in fields:
        present, value = _read_field(element, location)
        if present:
            present_fields.append(column)
        values.append(value)
    return values


def parse_customer_mgmt_action(action):
    """Flatten one Action into one row per Account (one row if it has none)."""
    action_values = _read_fields(action, ACTION_FIELDS, [])
    if None in action_values:
        raise ValueError("Action is missing ActionType or ActionTS")

    customer = action.find("Customer")
    if customer is None:
        raise ValueError("Action has no Customer element")

    customer_present = []
    customer_values = _read_fields(customer, CUSTOMER_FIELDS, customer_present)
    if customer_values[0] is None:
        raise ValueError("Customer is missing C_ID")

    accounts = customer.findall("Account") or [None]
    rows = []
    for account in accounts:
        present_fields = list(customer_present)
        if account is None:
            account_values = [None] * len(ACCOUNT_FIELDS)
        else:
            account_values = _read_fields(account, ACCOUNT_FIELDS, present_fields)
            if account_values[0] is None:
                raise ValueError("Account is missing CA_ID")
        rows.append(
            tuple(action_values + customer_values + account_values)
            + (",".join(present_fields),)
        )
    return rows


def parse_customer_mgmt_file(file_path):
    """Yield flattened CustomerMgmt rows in document (time) order."""
    file_path = Path(file_path)
    action_number = 0
    try:
        for _, element in ElementTree.iterparse(file_path, events=("end",)):
            if element.tag != ACTION_TAG:
                continue
            action_number += 1
            try:
                rows = parse_customer_mgmt_action(element)
            except ValueError as error:
                raise ValueError(
                    f"{file_path}: action {action_number}: {error}"
                ) from error
            element.clear()
            yield from rows
    except ElementTree.ParseError as error:
        raise ValueError(f"{file_path}: invalid XML: {error}") from error
