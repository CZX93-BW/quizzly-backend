"""Describe the generated content expected from the Gemini response."""

QUESTION_SCHEMA = {
    "type": "object",
    "properties": {
        "question_title": {"type": "string", "minLength": 1},
        "question_options": {
            "type": "array",
            "items": {"type": "string", "minLength": 1},
            "minItems": 4,
            "maxItems": 4,
        },
        "answer": {"type": "string", "minLength": 1},
    },
    "required": ["question_title", "question_options", "answer"],
    "additionalProperties": False,
}

QUIZ_RESPONSE_SCHEMA = {
    "type": "object",
    "properties": {
        "title": {"type": "string", "minLength": 1},
        "description": {"type": "string", "minLength": 1},
        "questions": {
            "type": "array",
            "items": QUESTION_SCHEMA,
            "minItems": 10,
            "maxItems": 10,
        },
    },
    "required": ["title", "description", "questions"],
    "additionalProperties": False,
}
