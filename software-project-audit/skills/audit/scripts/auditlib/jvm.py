"""JVM build files: Maven POMs, Gradle builds and settings, version catalogs and wrappers (pure file reading).

Everything here comes from the audited repository and is untrusted. Files are size-capped, XML with
entity declarations is rejected, and Gradle scripts are read with bounded patterns, never evaluated.
"""
from __future__ import annotations

import hashlib
import re
from pathlib import Path

from .dotnet import MAX_BYTES, _read, _xml

BUILD_DIRS_MAVEN = ("target",)
BUILD_DIRS_GRADLE = ("build", ".gradle")
KOTLIN_DIR = ".kotlin"
GRADLE_BUILD_FILES = ("build.gradle", "build.gradle.kts")
GRADLE_SETTINGS_FILES = ("settings.gradle", "settings.gradle.kts")
CATALOG_MAX_BYTES = 1_000_000
_PROP = re.compile(r"\$\{([^}]+)\}")


def _text(el, tag: str) -> "str | None":
    found = el.find(tag)
    return found.text.strip() if found is not None and found.text else None


def _resolve(value: "str | None", props: dict) -> "str | None":
    if value is None:
        return None
    for _ in range(5):  # nested properties, bounded
        new = _PROP.sub(lambda m: props.get(m.group(1), m.group(0)), value)
        if new == value:
            break
        value = new
    return value


# --- Maven --------------------------------------------------------------------------------------------

def read_pom(path: Path) -> dict:
    root = _xml(path)
    props = {}
    pel = root.find("properties")
    if pel is not None:
        props = {child.tag: (child.text or "").strip() for child in pel if isinstance(child.tag, str)}
    for key in ("version", "groupId", "artifactId"):
        if _text(root, key):
            props["project." + key] = _text(root, key)
    parent = root.find("parent")
    parent_info = None
    if parent is not None:
        parent_info = {"group": _text(parent, "groupId"), "artifact": _text(parent, "artifactId"),
                       "version": _text(parent, "version"), "relative_path": _text(parent, "relativePath")}
    mods = root.find("modules")
    modules = [m.text.strip().strip("/") for m in mods.findall("module") if m.text] if mods is not None else []
    deps = []
    for section in (root.find("dependencies"), root.find("dependencyManagement/dependencies")):
        if section is None:
            continue
        for d in section.findall("dependency"):
            deps.append({"group": _resolve(_text(d, "groupId"), props), "artifact": _resolve(_text(d, "artifactId"), props),
                         "version": _resolve(_text(d, "version"), props), "scope": _text(d, "scope")})
    plugins, argline, skip = [], None, False
    for plugin in list(root.iter("plugin")):
        group = _text(plugin, "groupId") or "org.apache.maven.plugins"
        artifact = _text(plugin, "artifactId") or ""
        plugins.append("%s:%s" % (group, artifact))
        if artifact == "maven-surefire-plugin":
            line = _text(plugin, "configuration/argLine")
            if line and "argLine}" not in line:  # @{argLine} / ${argLine} let a -DargLine agent through
                argline = line
            if (_text(plugin, "configuration/skipTests") or "").lower() == "true" or \
                    (_text(plugin, "configuration/skip") or "").lower() == "true":
                skip = True
    if (props.get("skipTests") or props.get("maven.test.skip") or "").lower() == "true":
        skip = True
    release = props.get("maven.compiler.release") or props.get("java.version") or props.get("maven.compiler.source")
    for plugin in root.iter("plugin"):
        if _text(plugin, "artifactId") == "maven-compiler-plugin":
            release = _resolve(_text(plugin, "configuration/release"), props) or release
    return {"modules": modules, "packaging": _text(root, "packaging") or "jar", "properties": props,
            "parent": parent_info, "dependencies": deps, "plugins": list(dict.fromkeys(plugins)),
            "surefire_argline": argline, "skip_tests": skip, "java_release": release}


# --- Gradle -------------------------------------------------------------------------------------------

_STR = r"""["']([^"'\n]+)["']"""
_PLUGIN_ID = re.compile(r"""(?:\bid\s*\(?\s*|\bapply\s*\(?\s*plugin\s*[:=]\s*)""" + _STR)
_PLUGINS_BLOCK = re.compile(r"\bplugins\s*\{([^{}]*)\}")
_PLUGIN_ALIAS = re.compile(r"\balias\s*\(\s*libs\.plugins\.([A-Za-z0-9_.\-]+)\s*\)")
_KOTLIN_PLUGIN = re.compile(r"""\bkotlin\s*\(\s*["']([A-Za-z0-9.\-]+)["']\s*\)""")
_CONFIGS = ("implementation", "api", "compileOnly", "runtimeOnly", "testImplementation", "testCompileOnly",
            "testRuntimeOnly", "annotationProcessor", "kapt", "ksp", "developmentOnly")
_CONF = "(" + "|".join(_CONFIGS) + ")"
_DEP_STR = re.compile(r"\b" + _CONF + r"""\s*\(?\s*(?:platform\s*\(\s*|enforcedPlatform\s*\(\s*)?""" + _STR)
_DEP_ALIAS = re.compile(r"\b" + _CONF + r"\s*\(?\s*(?:platform\s*\(\s*)?libs\.([A-Za-z0-9_.\-]+)")
_DEP_MAP = re.compile(r"\b" + _CONF + r"""\s*\(?\s*group\s*[:=]\s*""" + _STR + r"""\s*,\s*name\s*[:=]\s*""" + _STR +
                      r"""(?:\s*,\s*version\s*[:=]\s*""" + _STR + ")?")
_TOOLCHAIN = re.compile(r"(?:jvmToolchain\s*\(\s*(\d+)\s*\)|languageVersion(?:\.set\s*\(|\s*=)\s*JavaLanguageVersion\.of\s*\(\s*(\d+)\s*\))")
_SOURCE_COMPAT = re.compile(r"sourceCompatibility\s*=\s*(?:JavaVersion\.VERSION_(\d+)(?:_(\d+))?|['\"]?(\d+(?:\.\d+)?)['\"]?)")
_TESTS_OFF = re.compile(r"(?:tasks\.)?test\s*\{[^{}]*\benabled\s*=\s*false", re.S)


def _gradle_text(path: Path) -> str:
    text = _read(path).decode("utf-8", errors="replace")
    text = re.sub(r"/\*.*?\*/", " ", text, flags=re.S)
    return re.sub(r"(?m)//[^\n]*$", "", text)


def read_gradle_build(path: Path) -> dict:
    text = _gradle_text(path)
    plugins = _PLUGIN_ID.findall(text) + ["alias:" + a for a in _PLUGIN_ALIAS.findall(text)]
    plugins += ["org.jetbrains.kotlin." + k for block in _PLUGINS_BLOCK.findall(text)
                for k in _KOTLIN_PLUGIN.findall(block)]  # kotlin("test") in dependencies is not a plugin
    found = []  # (position, dependency) so the declaration order is kept across the notations
    for m in _DEP_MAP.finditer(text):
        found.append((m.start(), {"configuration": m.group(1),
                                  "notation": ":".join(x for x in m.group(2, 3, 4) if x)}))
    taken = {pos for pos, _ in found}
    for m in _DEP_STR.finditer(text):
        if m.start() not in taken and ":" in m.group(2):
            found.append((m.start(), {"configuration": m.group(1), "notation": m.group(2)}))
    for m in _DEP_ALIAS.finditer(text):
        alias = m.group(2)
        if alias.startswith(("plugins.", "versions.", "bundles.")):
            continue
        found.append((m.start(), {"configuration": m.group(1), "notation": "alias:" + alias}))
    toolchain = None
    t = _TOOLCHAIN.search(text)
    if t:
        toolchain = int(t.group(1) or t.group(2))
    compat = None
    c = _SOURCE_COMPAT.search(text)
    if c:
        if c.group(1):
            compat = c.group(1) if c.group(1) != "1" else c.group(2)
        else:
            compat = c.group(3)
            if compat and compat.startswith("1."):
                compat = compat[2:]
    return {"plugins": list(dict.fromkeys(plugins)), "dependencies": [d for _, d in sorted(found, key=lambda x: x[0])],
            "toolchain": toolchain, "source_compat": compat, "tests_disabled": bool(_TESTS_OFF.search(text))}


_INCLUDE = re.compile(r"\binclude\s*\(?((?:\s*" + _STR + r"\s*,?)+)\)?")
_INCLUDE_BUILD = re.compile(r"\bincludeBuild\s*\(?\s*" + _STR)


def read_settings(path: Path) -> dict:
    text = _gradle_text(path)
    includes = []
    for m in _INCLUDE.finditer(text):
        for name in re.findall(_STR, m.group(1)):
            includes.append(name.strip(":").replace(":", "/"))
    return {"includes": list(dict.fromkeys(includes)),
            "include_builds": [b.strip("./") or "." for b in _INCLUDE_BUILD.findall(text)]}


# --- Version catalog (a bounded subset of TOML) --------------------------------------------------------

_KV = re.compile(r'^\s*("?)([A-Za-z0-9_.\-]+)\1\s*=\s*(.+?)\s*$')


def _strip_comment(line: str) -> str:
    out, quote = [], None
    for ch in line:
        if quote:
            if ch == quote:
                quote = None
        elif ch in "\"'":
            quote = ch
        elif ch == "#":
            break
        out.append(ch)
    return "".join(out)


def _value(raw: str):
    raw = raw.strip()
    if raw[:1] in "\"'" and raw[-1:] == raw[:1]:
        return raw[1:-1]
    if raw.startswith("{") and raw.endswith("}"):
        table = {}
        for part in re.findall(r'([A-Za-z0-9_.\-]+)\s*=\s*("[^"]*"|\'[^\']*\'|\{[^}]*\})', raw[1:-1]):
            table[part[0]] = _value(part[1])
        return table
    return raw


def read_version_catalog(path: Path) -> dict:
    p = Path(path)
    if p.stat().st_size > CATALOG_MAX_BYTES:
        raise ValueError("%s is larger than %d bytes" % (p.name, CATALOG_MAX_BYTES))
    tables = {"versions": {}, "libraries": {}, "plugins": {}}
    section = None
    for line in p.read_text(encoding="utf-8", errors="replace").splitlines():
        line = _strip_comment(line).strip()
        if not line:
            continue
        if line.startswith("["):
            section = line.strip("[] ")
            continue
        m = _KV.match(line)
        if not m or section not in tables:
            continue
        key, value = m.group(2), _value(m.group(3))
        if "." in key and section != "versions":  # dotted keys: c.module = "…", c.version = "…"
            name, attr = key.rsplit(".", 1)
            entry = tables[section].setdefault(name, {})
            if isinstance(entry, dict):
                entry[attr] = value
            continue
        tables[section][key] = value
    versions = tables["versions"]

    def version_of(entry: dict) -> "str | None":
        v = entry.get("version")
        if isinstance(v, dict):
            return versions.get(v.get("ref")) if v.get("ref") else v.get("strictly") or v.get("require")
        if entry.get("version.ref"):
            return versions.get(entry["version.ref"])
        if entry.get("ref"):
            return versions.get(entry["ref"])
        return v

    libraries = {}
    for alias, entry in tables["libraries"].items():
        if isinstance(entry, str):
            libraries[alias] = entry
            continue
        module = entry.get("module") or (
            "%s:%s" % (entry["group"], entry["name"]) if entry.get("group") and entry.get("name") else None)
        if module:
            v = version_of(entry)
            libraries[alias] = module + (":" + v if v else "")
    plugins = {}
    for alias, entry in tables["plugins"].items():
        plugins[alias] = entry.split(":", 1)[0] if isinstance(entry, str) else entry.get("id")
    return {"versions": {k: v for k, v in versions.items() if isinstance(v, str)}, "libraries": libraries,
            "plugins": {k: v for k, v in plugins.items() if v}}


def catalog_alias(alias: str, names: dict) -> "str | None":
    """Resolve a `libs.a.b` accessor: '-', '_' and '.' are the same separator in Gradle accessors."""
    norm = lambda s: re.sub(r"[-_.]", ".", s).lower()  # noqa: E731
    want = norm(alias)
    for key, value in names.items():
        if norm(key) == want:
            return value
    return None


# --- Wrappers -----------------------------------------------------------------------------------------

def _properties(path: Path) -> dict:
    out = {}
    for line in _read(path).decode("utf-8", errors="replace").splitlines():
        line = line.strip()
        if not line or line.startswith(("#", "!")) or "=" not in line:
            continue
        k, v = line.split("=", 1)
        out[k.strip()] = v.strip().replace("\\:", ":").replace("\\=", "=")
    return out


def wrapper(directory: Path) -> "dict | None":
    d = Path(directory)
    for tool, rel in (("maven", ".mvn/wrapper/maven-wrapper.properties"),
                      ("gradle", "gradle/wrapper/gradle-wrapper.properties")):
        props = d / rel
        if props.is_file():
            url = _properties(props).get("distributionUrl")
            if not url:
                return None
            name = url.rsplit("/", 1)[-1]
            m = re.search(r"(?:apache-maven|gradle)-([0-9][^/]*?)-(?:bin|all)\.zip$", name)
            return {"tool": tool, "distribution_url": url, "version": m.group(1) if m else None}
    return None


def _base36(n: int) -> str:
    digits = "0123456789abcdefghijklmnopqrstuvwxyz"
    out = ""
    while n:
        n, r = divmod(n, 36)
        out = digits[r] + out
    return out or "0"


def _md5_36(url: str) -> str:
    return _base36(int(hashlib.md5(url.encode("utf-8")).hexdigest(), 16))  # nosec: a folder name, as Gradle uses


def gradle_dist_dir(url: str, gradle_home: Path) -> Path:
    """The folder the Gradle wrapper unpacks `url` into, under GRADLE_USER_HOME."""
    name = url.rsplit("/", 1)[-1]
    if name.endswith(".zip"):
        name = name[:-4]
    return Path(gradle_home) / "wrapper" / "dists" / name / _md5_36(url)


def maven_dist_dirs(url: str, m2_home: Path) -> list:
    """Folders the Maven wrapper may have unpacked `url` into: 3.3+ only-script, then the older jar wrapper."""
    name = url.rsplit("/", 1)[-1]
    main = name[:-4] if name.endswith(".zip") else name
    h = 0
    for ch in url.encode("utf-8"):
        h = (h * 31 + ch) % 4294967296
    base = Path(m2_home) / "wrapper" / "dists"
    short = main[:-4] if main.endswith("-bin") else main
    return [base / short / ("%x" % h), base / main / _md5_36(url)]


# --- Data access and migrations -------------------------------------------------------------------------

_DATA_ACCESS = (
    ("exposed", lambda c: c.startswith("org.jetbrains.exposed:")),
    ("jdbc-template", lambda c: c in ("org.springframework:spring-jdbc",
                                      "org.springframework.boot:spring-boot-starter-jdbc")),
    ("jooq", lambda c: c.startswith("org.jooq:") or c == "org.springframework.boot:spring-boot-starter-jooq"),
    ("jpa-hibernate", lambda c: c.startswith(("org.hibernate.orm:hibernate-core", "org.hibernate:hibernate-core",
                                              "jakarta.persistence:", "javax.persistence:"))
     or c == "org.springframework.boot:spring-boot-starter-data-jpa"),
    ("mybatis", lambda c: c.startswith("org.mybatis")),
    ("r2dbc", lambda c: c.startswith("io.r2dbc:") or c == "org.springframework.boot:spring-boot-starter-data-r2dbc"),
    ("spring-data-jpa", lambda c: c in ("org.springframework.data:spring-data-jpa",
                                        "org.springframework.boot:spring-boot-starter-data-jpa")),
    ("spring-data-mongodb", lambda c: c in ("org.springframework.data:spring-data-mongodb",
                                            "org.springframework.boot:spring-boot-starter-data-mongodb")),
)
_JDBC_DRIVERS = ("org.postgresql:postgresql", "com.mysql:mysql-connector-j", "mysql:mysql-connector-java",
                 "org.mariadb.jdbc:", "com.microsoft.sqlserver:mssql-jdbc", "com.oracle.database.jdbc:",
                 "com.h2database:h2", "org.xerial:sqlite-jdbc", "org.hsqldb:hsqldb", "com.zaxxer:HikariCP")
_JDBC_IMPORT = re.compile(r"^\s*import\s+java(?:x)?\.sql\.", re.M)


def data_access(coords: list, source_texts: list) -> list:
    """Data-access libraries from dependency coordinates (`group:artifact[:version]`) and source imports."""
    found = set()
    keys = [":".join(c.split(":")[:2]) for c in coords]
    for key in keys:
        for name, match in _DATA_ACCESS:
            if match(key):
                found.add(name)
        if key.startswith(_JDBC_DRIVERS) or key in ("org.springframework:spring-jdbc",
                                                     "org.springframework.boot:spring-boot-starter-jdbc"):
            found.add("jdbc")
    if any(_JDBC_IMPORT.search(t) for t in source_texts):
        found.add("jdbc")
    return sorted(found)


def migration_tools(coords: list, dirs: list) -> list:
    found = set()
    for c in coords:
        if c.startswith(("org.flywaydb:", "org.springframework.boot:spring-boot-starter-flyway")):
            found.add("flyway")
        if c.startswith(("org.liquibase:", "org.springframework.boot:spring-boot-starter-liquibase")):
            found.add("liquibase")
    for d in dirs:
        d = d.replace("\\", "/")
        if d.endswith("db/migration"):
            found.add("flyway")
        if d.endswith("db/changelog"):
            found.add("liquibase")
    return sorted(found)


__all__ = ["MAX_BYTES", "read_pom", "read_gradle_build", "read_settings", "read_version_catalog", "catalog_alias",
           "wrapper", "gradle_dist_dir", "maven_dist_dirs", "data_access", "migration_tools"]
