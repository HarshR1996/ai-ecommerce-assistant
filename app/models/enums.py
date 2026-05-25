import enum


class TaskType(str, enum.Enum):
    LISTING = "LISTING"
    IMAGE_GENERATION = "IMAGE_GENERATION"
    IMAGE_ANALYSIS = "IMAGE_ANALYSIS"
    COMBINED = "COMBINED"


class TaskStatus(str, enum.Enum):
    PENDING = "PENDING"
    PROCESSING = "PROCESSING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"


class ImageMode(str, enum.Enum):
    FAST = "fast"
    BUDGET = "budget"


class GenerationMethod(str, enum.Enum):
    AI_GENERATED = "ai_generated"
    CODE_GENERATED = "code_generated"


class ApiCallMode(str, enum.Enum):
    STANDARD = "standard"
    BATCH = "batch"
