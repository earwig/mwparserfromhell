import re

from docutils import nodes
from sphinx.util.nodes import make_refnode

REPO_URL = "https://github.com/earwig/mwparserfromhell"


def _link_releases(document):
    previous = None
    for section in reversed(list(document.findall(nodes.section))):
        version = section[0].astext()
        if not re.fullmatch(r"v[\d.]+", version):
            continue
        date = section[1]
        target = version
        if date.astext() == "Unreleased":
            target = "main"
        else:
            date[:] = [
                nodes.reference("", date.astext(), refuri=f"{REPO_URL}/tree/{version}")
            ]
        if previous:
            url = f"{REPO_URL}/compare/{previous}...{target}"
            date += nodes.Text(" (")
            date += nodes.reference("", "changes", refuri=url)
            date += nodes.Text(")")
        previous = version


def _link_issues(document):
    for text in list(document.findall(nodes.Text)):
        if not isinstance(text.parent, nodes.paragraph) or "#" not in text:
            continue
        parts = []
        start = 0
        for match in re.finditer(r"#(\d+)", text):
            if start < match.start():
                parts.append(nodes.Text(text[start : match.start()]))
            url = f"{REPO_URL}/issues/{match[1]}"
            parts.append(nodes.reference("", match[0], refuri=url))
            start = match.end()
        if parts:
            if start < len(text):
                parts.append(nodes.Text(text[start:]))
            text.parent.replace(text, parts)


def _link_api(app, document, docname):
    objects = {}
    py_objects = app.env.get_domain("py").get_objects()
    for fullname, _, kind, page, anchor, priority in py_objects:
        if priority < 0:
            continue
        name = fullname.replace(".__init__.", ".")
        objects[name] = (kind, page, anchor)
    for literal in list(document.findall(nodes.literal)):
        name = literal.astext().partition("(")[0]
        matches = [
            fullname
            for fullname, (kind, _, _) in objects.items()
            if (fullname == name or fullname.endswith("." + name))
            and ("." in name or kind in {"class", "exception", "function"})
        ]
        if len(matches) == 1:
            fullname = matches[0]
            _, page, anchor = objects[fullname]
            literal.replace_self(
                make_refnode(
                    app.builder, docname, page, anchor, literal.deepcopy(), fullname
                )
            )


def add_links_to_changelog(app, document, docname):
    if docname == "changelog":
        _link_releases(document)
        _link_issues(document)
        _link_api(app, document, docname)


def setup(app):
    app.connect("doctree-resolved", add_links_to_changelog)
    return {"parallel_read_safe": True, "parallel_write_safe": True}
