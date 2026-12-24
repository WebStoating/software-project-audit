from auditlib import jvmplugins


def _pkg(manager, plugins):
    return {"manager": manager, "build_plugins": plugins, "manifest": "pom.xml"}


def test_installer_plugin_switches():
    args, notes, blockers = jvmplugins.switches(_pkg("maven", ["com.github.eirslett:frontend-maven-plugin",
                                                               "org.apache.maven.plugins:maven-surefire-plugin"]))
    assert "-Dskip.installnodenpm" in args and "-Dskip.npm" in args and "-Dskip.yarn" in args
    assert notes == ["frontend-maven-plugin switched off: downloads Node and runs npm install"]
    assert blockers == []


def test_gradle_plugins_switch_off_task_types():
    args, notes, _ = jvmplugins.switches(_pkg("gradle", ["com.github.node-gradle.node", "nu.studer.jooq"]))
    (prop,) = [a for a in args if a.startswith("-P" + jvmplugins.DISABLE_PROPERTY + "=")]
    assert "com.github.gradle.node." in prop and "nu.studer.gradle.jooq." in prop
    assert len(notes) == 2 and all("switched off" in n for n in notes)


def test_plugin_switch_matches_only_its_manager():
    assert jvmplugins.switches(_pkg("gradle", ["io.fabric8:docker-maven-plugin"])) == ([], [], [])


def test_openapi_switched_off_only_for_remote_specs(tmp_path):
    (tmp_path / "pom.xml").write_text("<project><build><plugins><plugin><artifactId>openapi-generator-maven-plugin"
                                      "</artifactId><configuration><inputSpec>${project.basedir}/api.yaml</inputSpec>"
                                      "</configuration></plugin></plugins></build></project>")
    pkg = dict(_pkg("maven", ["org.openapitools:openapi-generator-maven-plugin"]), path=".")
    assert jvmplugins.switches(pkg, tmp_path) == ([], [], [])
    (tmp_path / "pom.xml").write_text((tmp_path / "pom.xml").read_text().replace(
        "${project.basedir}/api.yaml", "https://api.example.com/openapi.yaml"))
    args, notes, _ = jvmplugins.switches(pkg, tmp_path)
    assert args == ["-Dcodegen.skip=true"] and "fetches its input spec over the network" in notes[0]


def test_plugin_without_switch_blocks(monkeypatch):
    monkeypatch.setattr(jvmplugins, "KNOWN", jvmplugins.KNOWN + (
        {"id": "com.example:fetch-maven-plugin", "manager": "maven", "what": "downloads tools", "skip": None},))
    args, notes, blockers = jvmplugins.switches(_pkg("maven", ["com.example:fetch-maven-plugin"]))
    assert blockers == ["fetch-maven-plugin downloads tools and has no switch to turn it off"]
    assert all(e["skip"] for e in jvmplugins.KNOWN[:-1])  # every shipped entry has a verified switch


def test_openapi_spec_url_from_a_property_is_remote(tmp_path):
    pom = ("<project><properties><spec.url>https://api.example.com/openapi.yaml</spec.url></properties><build><plugins>"
           "<plugin><artifactId>openapi-generator-maven-plugin</artifactId><configuration><inputSpec>${spec.url}"
           "</inputSpec></configuration></plugin></plugins></build></project>")
    (tmp_path / "pom.xml").write_text(pom)
    pkg = dict(_pkg("maven", ["org.openapitools:openapi-generator-maven-plugin"]), path=".")
    assert jvmplugins.switches(pkg, tmp_path)[0] == ["-Dcodegen.skip=true"]
    (tmp_path / "pom.xml").write_text(pom.replace("<spec.url>https://api.example.com/openapi.yaml</spec.url>", ""))
    assert jvmplugins.switches(pkg, tmp_path)[0] == ["-Dcodegen.skip=true"]  # unknown: assume the network
