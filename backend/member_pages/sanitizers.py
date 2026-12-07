import bleach
import html5lib
import tinycss2


MAX_CUSTOM_HTML_LENGTH = 50000
MAX_CUSTOM_CSS_LENGTH = 20000

ALLOWED_HTML_TAGS = {
    "a", "p", "br", "hr", "strong", "b", "em", "i", "u", "s",
    "ul", "ol", "li", "blockquote", "h2", "h3", "h4",
    "div", "span", "section",
}

ALLOWED_HTML_ATTRIBUTES = {
    "a": ["href", "title"],
    "div": ["class"],
    "span": ["class"],
    "section": ["class"],
}

ALLOWED_CSS_PROPERTIES = {
    "color", "background-color",
    "font-family", "font-size", "font-weight", "font-style",
    "line-height", "letter-spacing", "text-align", "text-decoration",
    "text-transform", "white-space",
    "margin", "margin-top", "margin-bottom", "margin-left", "margin-right",
    "padding", "padding-top", "padding-bottom", "padding-left", "padding-right",
    "border", "border-color", "border-width", "border-style", "border-radius",
    "max-width", "min-width", "width",
    "display", "gap", "list-style-type",
}

ALLOWED_CSS_FUNCTIONS = {
    "rgb", "rgba", "hsl", "hsla", "calc", "min", "max", "clamp",
}


def sanitize_member_html(value):
    if not isinstance(value, str):
        raise ValueError("محتوای HTML باید متن باشد.")
    if len(value) > MAX_CUSTOM_HTML_LENGTH:
        raise ValueError("حجم HTML سفارشی بیش از حد مجاز است.")

    fragment = html5lib.parseFragment(
        value,
        treebuilder="etree",
        namespaceHTMLElements=False,
    )
    dangerous_tags = {
        "script", "style", "iframe", "object", "embed",
        "svg", "math", "template", "noscript",
    }

    def remove_dangerous_elements(parent):
        previous = None
        for child in list(parent):
            tag = str(child.tag).split("}")[-1].lower()

            if tag in dangerous_tags:
                tail = child.tail or ""
                parent.remove(child)
                if previous is not None:
                    previous.tail = (previous.tail or "") + tail
                else:
                    parent.text = (parent.text or "") + tail
                continue

            remove_dangerous_elements(child)
            previous = child

    remove_dangerous_elements(fragment)

    parsed_html = html5lib.serialize(
        fragment,
        tree="etree",
        quote_attr_values="always",
        omit_optional_tags=False,
    )

    return bleach.clean(
        parsed_html,
        tags=ALLOWED_HTML_TAGS,
        attributes=ALLOWED_HTML_ATTRIBUTES,
        protocols={"http", "https", "mailto"},
        strip=True,
        strip_comments=True,
    )


def _safe_css_tokens(tokens):
    for token in tokens:
        if token.type in {
            "url", "bad-url", "string", "bad-string",
            "at-keyword", "error",
        }:
            return False

        if token.type == "literal" and token.value == "<":
            return False

        if token.type == "function":
            if token.lower_name not in ALLOWED_CSS_FUNCTIONS:
                return False
            if not _safe_css_tokens(token.arguments):
                return False

        if token.type in {"() block", "[] block", "{} block"}:
            if not _safe_css_tokens(token.content):
                return False

    return True


def sanitize_member_css(value):
    if not isinstance(value, str):
        raise ValueError("محتوای CSS باید متن باشد.")
    if len(value) > MAX_CUSTOM_CSS_LENGTH:
        raise ValueError("حجم CSS سفارشی بیش از حد مجاز است.")

    declarations = tinycss2.parse_declaration_list(
        value,
        skip_comments=True,
        skip_whitespace=True,
    )
    safe_declarations = []

    for declaration in declarations:
        if declaration.type != "declaration":
            raise ValueError(
                "فقط تعریف ویژگی‌های CSS مجاز است؛ از selector و دستورهای @ استفاده نکنید."
            )

        name = declaration.lower_name
        if name not in ALLOWED_CSS_PROPERTIES or declaration.important:
            continue

        if not _safe_css_tokens(declaration.value):
            continue

        serialized = tinycss2.serialize(declaration.value).strip()
        if serialized:
            safe_declarations.append("{}: {}".format(name, serialized))

    if not safe_declarations:
        return ""

    return ".mp-custom-content { " + "; ".join(safe_declarations) + "; }"
