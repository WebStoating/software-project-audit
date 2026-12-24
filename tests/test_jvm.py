import shutil
import subprocess
from pathlib import Path

import pytest

from auditlib import jvm
from helpers import FIXTURES

JAVA = FIXTURES / "java-app"
KOTLIN = FIXTURES / "kotlin-app"


def test_read_pom_modules_and_properties():
    pom = jvm.read_pom(JAVA / "pom.xml")
    assert pom["modules"] == ["api", "data", "tools"]
    assert pom["packaging"] == "pom"
    assert pom["java_release"] == "21"
    assert pom["parent"]["artifact"] == "spring-boot-starter-parent"


def test_read_pom_resolves_property_versions(tmp_path):
    (tmp_path / "pom.xml").write_text(
        '<project xmlns="http://maven.apache.org/POM/4.0.0"><properties><lib.version>1.2.3</lib.version>'
        '</properties><dependencies><dependency><groupId>g</groupId><artifactId>a</artifactId>'
        '<version>${lib.version}</version><scope>test</scope></dependency></dependencies>'
        '<build><plugins><plugin><groupId>org.apache.maven.plugins</groupId><artifactId>maven-surefire-plugin'
        '</artifactId><configuration><argLine>-Xmx1g</argLine><skipTests>true</skipTests></configuration>'
        '</plugin></plugins></build></project>')
    pom = jvm.read_pom(tmp_path / "pom.xml")
    assert pom["dependencies"] == [{"group": "g", "artifact": "a", "version": "1.2.3", "scope": "test"}]
    assert pom["plugins"] == ["org.apache.maven.plugins:maven-surefire-plugin"]
    assert pom["surefire_argline"] == "-Xmx1g" and pom["skip_tests"] is True


def test_pom_argline_placeholder_is_not_literal(tmp_path):
    (tmp_path / "pom.xml").write_text(
        "<project><build><plugins><plugin><artifactId>maven-surefire-plugin</artifactId><configuration>"
        "<argLine>@{argLine} -Xmx1g</argLine></configuration></plugin></plugins></build></project>")
    assert jvm.read_pom(tmp_path / "pom.xml")["surefire_argline"] is None


def test_pom_with_entity_rejected(tmp_path):
    (tmp_path / "pom.xml").write_text('<!DOCTYPE p [<!ENTITY x "y">]><project>&x;</project>')
    with pytest.raises(ValueError):
        jvm.read_pom(tmp_path / "pom.xml")


def test_read_gradle_build_kts():
    b = jvm.read_gradle_build(KOTLIN / "app" / "build.gradle.kts")
    assert "alias:spring.boot" in b["plugins"] and "alias:kotlin.jvm" in b["plugins"]
    assert {"configuration": "implementation", "notation": "alias:exposed.jdbc"} in b["dependencies"]
    assert {"configuration": "implementation",
            "notation": "org.springframework.boot:spring-boot-starter-web"} in b["dependencies"]
    assert b["source_compat"] == "21" and b["toolchain"] is None and b["tests_disabled"] is False


def test_read_gradle_toolchain_and_disabled_tests(tmp_path):
    (tmp_path / "build.gradle.kts").write_text(
        'plugins { id("org.springframework.boot") version "4.2.1" }\n'
        "kotlin { jvmToolchain(17) }\ntasks.test { enabled = false }\n")
    b = jvm.read_gradle_build(tmp_path / "build.gradle.kts")
    assert b["toolchain"] == 17 and b["tests_disabled"] is True
    assert "org.springframework.boot" in b["plugins"]


def test_read_gradle_groovy_notations(tmp_path):
    (tmp_path / "build.gradle").write_text(
        "plugins {\n  id 'java'\n  id 'com.github.node-gradle.node' version '7.1.0'\n}\n"
        "java { toolchain { languageVersion = JavaLanguageVersion.of(21) } }\n"
        "dependencies {\n  implementation 'org.mybatis:mybatis:3.6.0'\n"
        "  runtimeOnly group: 'org.postgresql', name: 'postgresql', version: '42.7.4'\n"
        "  testImplementation(\"org.junit.jupiter:junit-jupiter\")\n}\n")
    b = jvm.read_gradle_build(tmp_path / "build.gradle")
    notations = [d["notation"] for d in b["dependencies"]]
    assert notations == ["org.mybatis:mybatis:3.6.0", "org.postgresql:postgresql:42.7.4",
                         "org.junit.jupiter:junit-jupiter"]
    assert b["toolchain"] == 21 and "com.github.node-gradle.node" in b["plugins"]


def test_read_settings_includes(tmp_path):
    (tmp_path / "settings.gradle").write_text(
        "rootProject.name = 'x'\ninclude 'api', ':libs:core'\ninclude(\"web\")\nincludeBuild('build-logic')\n")
    s = jvm.read_settings(tmp_path / "settings.gradle")
    assert s == {"includes": ["api", "libs/core", "web"], "include_builds": ["build-logic"]}
    assert jvm.read_settings(KOTLIN / "settings.gradle.kts") == {"includes": ["app"], "include_builds": []}


def test_version_catalog_minimal_toml(tmp_path):
    cat = jvm.read_version_catalog(KOTLIN / "gradle" / "libs.versions.toml")
    assert cat["versions"]["exposed"] == "1.6.2"
    assert cat["libraries"]["exposed-jdbc"] == "org.jetbrains.exposed:exposed-jdbc:1.6.2"
    assert cat["plugins"]["spring-boot"] == "org.springframework.boot"
    (tmp_path / "libs.versions.toml").write_text(
        '# comment\n[versions]\n"quoted" = "1.0" # trailing\n[libraries]\n'
        'a = "g:a:2.0"\nb = { group = "g", name = "b", version = "3.0" }\nc.module = "g:c"\nc.version = "4"\n'
        "[bundles]\nall = [\"a\", \"b\"]\n")
    cat = jvm.read_version_catalog(tmp_path / "libs.versions.toml")
    assert cat["versions"] == {"quoted": "1.0"}
    assert cat["libraries"] == {"a": "g:a:2.0", "b": "g:b:3.0", "c": "g:c:4"}
    (tmp_path / "big.toml").write_text("x" * 2_000_000)
    with pytest.raises(ValueError):
        jvm.read_version_catalog(tmp_path / "big.toml")


def test_wrapper_properties():
    m = jvm.wrapper(JAVA)
    assert m == {"tool": "maven", "version": "3.9.16",
                 "distribution_url": "https://repo.maven.apache.org/maven2/org/apache/maven/apache-maven/3.9.16/"
                                     "apache-maven-3.9.16-bin.zip"}
    g = jvm.wrapper(KOTLIN)
    assert g["tool"] == "gradle" and g["version"] == "9.9.4"
    assert g["distribution_url"] == "https://services.gradle.org/distributions/gradle-9.9.4-bin.zip"
    assert jvm.wrapper(FIXTURES / "py-app") is None


def test_gradle_dist_dir_hash(tmp_path):
    # the folder name Gradle itself uses for gradle-8.5-bin.zip (base-36 MD5 of the URL)
    d = jvm.gradle_dist_dir("https://services.gradle.org/distributions/gradle-8.5-bin.zip", tmp_path)
    assert d == tmp_path / "wrapper" / "dists" / "gradle-8.5-bin" / "5t9huq95ubn472n8rpzujfbqh"


@pytest.mark.skipif(shutil.which("sh") is None, reason="no sh")
def test_maven_dist_dir_matches_the_wrapper_script(tmp_path):
    url = "https://repo.maven.apache.org/maven2/org/apache/maven/apache-maven/3.9.16/apache-maven-3.9.16-bin.zip"
    # hash_string as maven-wrapper 3.3's only-script mvnw defines it
    script = ('hash_string() { str="${1:-}" h=0; while [ -n "$str" ]; do char="${str%"${str#?}"}"; '
              'h=$(((h * 31 + $(LC_CTYPE=C printf %d "\'$char")) % 4294967296)); str="${str#?}"; done; '
              'printf %x\\\\n $h; }; hash_string "$1"')
    expected = subprocess.run(["sh", "-c", script, "sh", url], capture_output=True, text=True).stdout.strip()
    dirs = jvm.maven_dist_dirs(url, tmp_path)
    assert tmp_path / "wrapper" / "dists" / "apache-maven-3.9.16" / expected in dirs


def test_data_access_values():
    coords = ["org.springframework.boot:spring-boot-starter-data-jpa", "org.springframework.boot:spring-boot-starter-jdbc",
              "org.mybatis:mybatis", "org.jooq:jooq", "org.jetbrains.exposed:exposed-jdbc",
              "org.springframework.boot:spring-boot-starter-data-mongodb", "io.r2dbc:r2dbc-postgresql",
              "org.postgresql:postgresql"]
    assert jvm.data_access(coords, []) == ["exposed", "jdbc", "jdbc-template", "jooq", "jpa-hibernate", "mybatis",
                                           "r2dbc", "spring-data-jpa", "spring-data-mongodb"]
    assert jvm.data_access([], ["import java.sql.Connection;"]) == ["jdbc"]
    assert jvm.data_access(["org.hibernate.orm:hibernate-core"], []) == ["jpa-hibernate"]


def test_migration_tools():
    assert jvm.migration_tools(["org.flywaydb:flyway-core"], []) == ["flyway"]
    assert jvm.migration_tools([], ["src/main/resources/db/changelog"]) == ["liquibase"]
    assert jvm.migration_tools(["org.liquibase:liquibase-core"], ["src/main/resources/db/migration"]) == \
        ["flyway", "liquibase"]


def test_read_gradle_build_apply_plugin_and_kotlin_test(tmp_path):
    groovy = tmp_path / "build.gradle"
    groovy.write_text("apply plugin: 'com.github.node-gradle.node'\napply plugin: \"java\"\n")
    assert jvm.read_gradle_build(groovy)["plugins"] == ["com.github.node-gradle.node", "java"]
    kts = tmp_path / "build.gradle.kts"
    kts.write_text('plugins { kotlin("jvm") version "2.5.0" }\napply(plugin = "com.github.node-gradle.node")\n'
                   'dependencies { testImplementation(kotlin("test")) }\n')
    got = jvm.read_gradle_build(kts)["plugins"]
    assert sorted(got) == ["com.github.node-gradle.node", "org.jetbrains.kotlin.jvm"]
