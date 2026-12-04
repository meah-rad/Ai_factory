"""M06 工作区接口的数据结构（Day 5）。

约定：工作区路径**不落库**（ADR-019），所以这里没有任何 id 字段，
`path` 一律是「相对项目根目录的 POSIX 路径」，空串表示根目录本身。
"""

from __future__ import annotations

import uuid
from typing import Literal

from pydantic import BaseModel, Field

NodeKind = Literal["file", "dir"]


class TreeEntry(BaseModel):
    path: str
    name: str
    kind: NodeKind
    size: int | None = None


class TreeOut(BaseModel):
    path: str
    entries: list[TreeEntry]
    truncated: bool = False


class FileOut(BaseModel):
    path: str
    size: int
    content: str
    truncated: bool = False


class FileWriteIn(BaseModel):
    path: str = Field(min_length=1, max_length=512)
    # 上限的权威在 service（按 UTF-8 字节数判定，超限 413）；这里放宽一倍，
    # 让「太大的文件」走到 413 而不是 422 —— 两码语义不同。
    content: str = Field(max_length=4_000_000)
    # 不传就不提交，只写盘 —— Agent 往往连续写多个文件后统一 commit。
    commit_message: str | None = Field(default=None, max_length=200)


class GitStatusEntry(BaseModel):
    # 两位状态码（` M`、`A `、`??` ……），直接沿用 git porcelain 语义，不另造一套。
    status: str
    path: str


class GitStatusOut(BaseModel):
    branch: str
    dirty: bool
    entries: list[GitStatusEntry]


class GitDiffOut(BaseModel):
    # 空字符串表示该文件没有未提交的变更（已提交/未跟踪文件由 service 兜底）。
    path: str
    diff: str
    truncated: bool = False


class GitCommitEntry(BaseModel):
    sha: str
    subject: str
    author: str
    committed_at: str


class GitLogOut(BaseModel):
    entries: list[GitCommitEntry]


class CommitIn(BaseModel):
    message: str = Field(min_length=1, max_length=200)


class CommitOut(BaseModel):
    sha: str
    message: str
    files_changed: int


class ExecIn(BaseModel):
    argv: list[str] = Field(min_length=1, max_length=64)
    timeout_seconds: int = Field(default=30, ge=1, le=120)
    env: dict[str, str] | None = None


class ExecOut(BaseModel):
    exit_code: int
    stdout: str
    stderr: str
    duration_ms: int
    truncated: bool
    timed_out: bool


class WorkspaceOut(BaseModel):
    project_id: uuid.UUID
    path: str
    initialized: bool
    branch: str | None = None
    head: str | None = None
