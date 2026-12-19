from google.protobuf.internal import containers as _containers
from google.protobuf import descriptor as _descriptor
from google.protobuf import message as _message
from collections.abc import Mapping as _Mapping
from typing import ClassVar as _ClassVar, Optional as _Optional

DESCRIPTOR: _descriptor.FileDescriptor

class GetHealthRequest(_message.Message):
    __slots__ = ()
    def __init__(self) -> None: ...

class GetHealthResponse(_message.Message):
    __slots__ = ("status", "models_loaded", "current_model", "websocket_connections", "compute_device", "gpu_count")
    STATUS_FIELD_NUMBER: _ClassVar[int]
    MODELS_LOADED_FIELD_NUMBER: _ClassVar[int]
    CURRENT_MODEL_FIELD_NUMBER: _ClassVar[int]
    WEBSOCKET_CONNECTIONS_FIELD_NUMBER: _ClassVar[int]
    COMPUTE_DEVICE_FIELD_NUMBER: _ClassVar[int]
    GPU_COUNT_FIELD_NUMBER: _ClassVar[int]
    status: str
    models_loaded: int
    current_model: str
    websocket_connections: int
    compute_device: str
    gpu_count: int
    def __init__(self, status: _Optional[str] = ..., models_loaded: _Optional[int] = ..., current_model: _Optional[str] = ..., websocket_connections: _Optional[int] = ..., compute_device: _Optional[str] = ..., gpu_count: _Optional[int] = ...) -> None: ...

class PredictRequest(_message.Message):
    __slots__ = ("image", "model_name")
    IMAGE_FIELD_NUMBER: _ClassVar[int]
    MODEL_NAME_FIELD_NUMBER: _ClassVar[int]
    image: bytes
    model_name: str
    def __init__(self, image: _Optional[bytes] = ..., model_name: _Optional[str] = ...) -> None: ...

class PredictResponse(_message.Message):
    __slots__ = ("class_name", "confidence", "probabilities", "model_name")
    class ProbabilitiesEntry(_message.Message):
        __slots__ = ("key", "value")
        KEY_FIELD_NUMBER: _ClassVar[int]
        VALUE_FIELD_NUMBER: _ClassVar[int]
        key: str
        value: float
        def __init__(self, key: _Optional[str] = ..., value: _Optional[float] = ...) -> None: ...
    CLASS_NAME_FIELD_NUMBER: _ClassVar[int]
    CONFIDENCE_FIELD_NUMBER: _ClassVar[int]
    PROBABILITIES_FIELD_NUMBER: _ClassVar[int]
    MODEL_NAME_FIELD_NUMBER: _ClassVar[int]
    class_name: str
    confidence: float
    probabilities: _containers.ScalarMap[str, float]
    model_name: str
    def __init__(self, class_name: _Optional[str] = ..., confidence: _Optional[float] = ..., probabilities: _Optional[_Mapping[str, float]] = ..., model_name: _Optional[str] = ...) -> None: ...

class WatchDownloadRequest(_message.Message):
    __slots__ = ("job_id",)
    JOB_ID_FIELD_NUMBER: _ClassVar[int]
    job_id: str
    def __init__(self, job_id: _Optional[str] = ...) -> None: ...

class WatchDownloadResponse(_message.Message):
    __slots__ = ("job_id", "status", "message", "dataset_name", "dataset_path", "error", "created_at", "completed_at")
    JOB_ID_FIELD_NUMBER: _ClassVar[int]
    STATUS_FIELD_NUMBER: _ClassVar[int]
    MESSAGE_FIELD_NUMBER: _ClassVar[int]
    DATASET_NAME_FIELD_NUMBER: _ClassVar[int]
    DATASET_PATH_FIELD_NUMBER: _ClassVar[int]
    ERROR_FIELD_NUMBER: _ClassVar[int]
    CREATED_AT_FIELD_NUMBER: _ClassVar[int]
    COMPLETED_AT_FIELD_NUMBER: _ClassVar[int]
    job_id: str
    status: str
    message: str
    dataset_name: str
    dataset_path: str
    error: str
    created_at: str
    completed_at: str
    def __init__(self, job_id: _Optional[str] = ..., status: _Optional[str] = ..., message: _Optional[str] = ..., dataset_name: _Optional[str] = ..., dataset_path: _Optional[str] = ..., error: _Optional[str] = ..., created_at: _Optional[str] = ..., completed_at: _Optional[str] = ...) -> None: ...
