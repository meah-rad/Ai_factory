from app.modules.m02_projects.models.project import PROJECT_MEMBER_ROLES, ProjectMember
from app.modules.m02_projects.service.project_access import _PROJECT_ROLE_CAPS


def test_project_member_roles_are_editor_and_viewer() -> None:
    assert PROJECT_MEMBER_ROLES == ("editor", "viewer")


def test_editor_can_write_but_not_admin_actions() -> None:
    assert "project:write" in _PROJECT_ROLE_CAPS["editor"]
    assert "project:read" in _PROJECT_ROLE_CAPS["editor"]
    assert "deploy:execute" not in _PROJECT_ROLE_CAPS["editor"]
    assert "team:manage" not in _PROJECT_ROLE_CAPS["editor"]


def test_viewer_is_read_only() -> None:
    assert _PROJECT_ROLE_CAPS["viewer"] == {"project:read"}


def test_project_member_table_and_columns() -> None:
    assert ProjectMember.__tablename__ == "m02_project_members"
    columns = ProjectMember.__table__.columns
    assert {"project_id", "user_id", "role", "added_by", "created_at"} <= set(columns.keys())
    assert [column.name for column in ProjectMember.__table__.primary_key.columns] == [
        "project_id",
        "user_id",
    ]


def test_project_member_role_default_is_viewer() -> None:
    default = ProjectMember.__table__.columns["role"].server_default
    assert default is not None
    assert "viewer" in str(default.arg)
