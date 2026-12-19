"""界面层入口包：声明六个 Streamlit 页面模块，供 app.py 以「只渲染当前页」的方式取用。

职责：划定 ui 包的边界——数据集、手动流程、智能体、自动化对比、结果看板、运行回放六个页面，
外加 theme/common/errors 三个横切模块；本文件自身不写任何逻辑，保持零副作用。

为何这样设计：app.py 用 st.radio 单页导航，页面模块在被 import 的那一刻不能碰 session_state、
也不能发出任何 markdown，否则会在渲染前就写乱页面；因此包初始化只做声明，
公共能力沉到 theme/common/errors，而不是在 __init__ 里再包一层跳转。

上下游契约：上游是 app.py（from ui import agent_page, ..., theme）；
下游是 ui/ 下各页面模块。页面之间不互相 import，只共享 theme/common/errors。
"""
