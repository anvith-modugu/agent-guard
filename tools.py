# Small, simulated documents for the neural demo.
DOCUMENTS = {
    "project_notes": "AgentGuard checks tool permissions, budgets, and prerequisites.",
}

# Python owns these policies. The model only supplies tool arguments.
POLICIES = {
    "search": {
        "cost": 20,
        "requiredTools": [],
        "parameter": "query",
        "description": "Search demo documents using a keyword.",
    },
    "read": {
        "cost": 10,
        "requiredTools": ["search"],
        "parameter": "document_id",
        "description": "Read a demo document by ID. Search must run first.",
    },
}

# Describe each tool's arguments to the model.
TOOL_SCHEMAS = [
    {
        "type": "function",
        "function": {
            "name": name,
            "description": policy["description"],
            "strict": True,
            "parameters": {
                "type": "object",
                "properties": {policy["parameter"]: {"type": "string"}},
                "required": [policy["parameter"]],
                "additionalProperties": False,
            },
        },
    }
    for name, policy in POLICIES.items()
]


def execute_tool(name, arguments):
    # Read the argument belonging to this registered tool.
    value = arguments[POLICIES[name]["parameter"]]

    if name == "search":
        return {
            "document_ids": [
                document_id
                for document_id, text in DOCUMENTS.items()
                if value.lower() in (document_id + " " + text).lower()
            ]
        }

    if name == "read":
        if value not in DOCUMENTS:
            raise ValueError("Unknown document_id.")
        return {"document_id": value, "content": DOCUMENTS[value]}

    raise ValueError("Unknown tool.")
