"""所有模块 ORM 表的汇总导入点（只给 Alembic 用）。

Alembic 的 autogenerate 依赖 metadata 里「已经 import 过的表」。新增模块的表时，
在这里加一行 import —— 忘记加的表现是：autogenerate 生成了 drop_table，
或者新表压根没进迁移。

运行期应用**不要** import 本模块：它为了让 metadata 完整而加载所有模块的 models，
违反「模块之间不互相 import」的意图。
"""

from __future__ import annotations


def import_all_models() -> None:
    # noqa 注释：import 本身就是为了副作用
    from app.modules.m01_users.models import audit  # noqa: F401
    from app.modules.m01_users.models import locale  # noqa: F401
    from app.modules.m01_users.models import team  # noqa: F401
    from app.modules.m01_users.models import token  # noqa: F401
    from app.modules.m01_users.models import user  # noqa: F401
    from app.modules.m02_projects.models import project  # noqa: F401
    from app.modules.m03_agents.models import agent  # noqa: F401
    from app.modules.m03_agents.models import dev  # noqa: F401
    from app.modules.m03_agents.models import graph  # noqa: F401
    from app.modules.m04_models.models import provider  # noqa: F401
    from app.modules.m05_skills.models import skill  # noqa: F401
    from app.modules.m07_test_center.models import test_run  # noqa: F401
    from app.modules.m08_release.models import deploy  # noqa: F401
    from app.modules.m08_release.models import image  # noqa: F401
    from app.modules.m09_runtime.models import runtime  # noqa: F401
    from app.modules.m10_market.models import market, template  # noqa: F401
    from app.modules.m11_analytics.models import analytics  # noqa: F401
    from app.modules.m12_production.models import production  # noqa: F401
