from datetime import datetime
from typing import Any, Literal, Optional

from pydantic import BaseModel, EmailStr, Field


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class MeResponse(BaseModel):
    id: str
    email: EmailStr
    role: Literal["admin", "merchant"]
    merchant_id: Optional[str]


class MerchantCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=128)


class MerchantResponse(BaseModel):
    id: str
    name: str
    status: str
    created_at: datetime


class MerchantUpdateRequest(BaseModel):
    name: Optional[str] = None
    status: Optional[Literal["active", "inactive"]] = None


class MerchantUserCreateRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)


class MerchantUserUpdateRequest(BaseModel):
    email: Optional[EmailStr] = None
    password: Optional[str] = Field(default=None, min_length=8, max_length=128)
    status: Optional[Literal["active", "inactive"]] = None


class MerchantUserResponse(BaseModel):
    id: str
    email: EmailStr
    role: str
    merchant_id: Optional[str]
    status: str
    created_at: datetime


Category = Literal[
    "宠物用品",
    "运动户外",
    "健身器材",
    "家居日用",
    "庭院用品",
    "五金工具",
]


class CategoryTemplateResponse(BaseModel):
    id: str
    category: str
    prompt_template: str
    negative_prompt: str
    style_lora: str
    color_palette: str
    aspect_ratio: str


class CategoryTemplateUpsertRequest(BaseModel):
    category: str
    prompt_template: str
    negative_prompt: str
    style_lora: str
    color_palette: str
    aspect_ratio: str


class PipelineCreateRequest(BaseModel):
    name: str
    category: Category


class PipelineResponse(BaseModel):
    id: str
    name: str
    category: str
    created_at: datetime


class AssetResponse(BaseModel):
    id: str
    kind: str
    storage_path: str
    metadata: dict[str, Any]
    created_at: datetime


Resolution = Literal["720p", "1080p", "4k"]


class CreateRunRequest(BaseModel):
    enabled_nodes: list[str] = []
    reverse_text: Optional[str] = None
    reverse_asset_id: Optional[str] = None
    reverse_model: Optional[str] = None
    image_prompt: Optional[str] = None
    image_asset_id: Optional[str] = None
    image_model: Optional[str] = None
    image_ratio: Optional[str] = None
    video_prompt: Optional[str] = None
    video_asset_id: Optional[str] = None
    video_model: Optional[str] = None
    duration_seconds: int = 60
    resolution: Resolution = "1080p"
    fps: int = 30


class StepRunResponse(BaseModel):
    id: str
    step_key: str
    step_order: int
    status: str
    input_snapshot: dict[str, Any]
    output_refs: list[dict[str, Any]]
    error_message: Optional[str]


class RunResponse(BaseModel):
    id: str
    status: str
    progress_pct: int
    error_message: Optional[str]
    steps: list[StepRunResponse]
    outputs: list[dict[str, Any]]
    created_at: datetime
    updated_at: datetime


class RunSummaryResponse(BaseModel):
    id: str
    status: str
    progress_pct: int
    error_message: Optional[str]
    created_at: datetime
    updated_at: datetime


class NodeConfigResponse(BaseModel):
    id: str
    node_key: str
    provider: str
    api_base: str
    model_params: dict[str, Any]
    queue_name: Optional[str]
    enabled: bool
    created_at: datetime
    updated_at: datetime


class NodeConfigUpdateRequest(BaseModel):
    provider: str
    api_base: str
    api_key: Optional[str] = None
    model_params: dict[str, Any] = {}
    queue_name: Optional[str] = None
    enabled: bool = True


class NodeLogResponse(BaseModel):
    id: str
    run_id: str
    node_key: str
    status: str
    provider: Optional[str]
    input_snapshot: dict[str, Any]
    output_snapshot: dict[str, Any]
    error_message: Optional[str]
    started_at: Optional[datetime]
    finished_at: Optional[datetime]
    created_at: datetime


class ReversePromptRequest(BaseModel):
    model_type: Literal["ai", "video", "image"]
    asset_id: Optional[str] = None
    text: Optional[str] = None


class ReversePromptResponse(BaseModel):
    model_type: str
    prompt: str
    raw: dict[str, Any]


class WorkflowFunctionRequest(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    model: str = Field(min_length=1, max_length=128)
    mode: str = Field(min_length=1, max_length=64)
    count: int = Field(ge=1, le=999)
    enabled: bool = True


class WorkflowFunctionResponse(BaseModel):
    id: str
    function_key: str
    name: str
    model: str
    mode: str
    count: int
    enabled: bool
    status: str
    created_at: datetime
    updated_at: datetime


class WorkflowFunctionListResponse(BaseModel):
    items: list[WorkflowFunctionResponse]
    total: int


class UploadSessionResponse(BaseModel):
    id: str
    status: str
    received_size: int
    total_size: int
    uploaded_parts: list[int] = []


class UploadSessionCreateRequest(BaseModel):
    kind: str
    filename: str
    content_type: str
    total_size: int
