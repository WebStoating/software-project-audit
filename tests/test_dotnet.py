from pathlib import Path

import pytest

from auditlib import dotnet
from helpers import FIXTURES

APP = FIXTURES / "dotnet-app"
SLN_PROJECTS = ["src/Shop.Api/Shop.Api.csproj", "src/Shop.Data/Shop.Data.csproj",
                "tests/Shop.Tests/Shop.Tests.csproj"]


def test_solution_projects_sln():
    # the "src" solution folder has no project extension and is left out
    assert dotnet.solution_projects(APP / "DotnetApp.sln") == SLN_PROJECTS


def test_solution_projects_slnx(tmp_path):
    slnx = tmp_path / "App.slnx"
    slnx.write_text('<Solution>\n  <Folder Name="/src/">\n'
                    '    <Project Path="src/Shop.Api/Shop.Api.csproj" />\n'
                    '    <Project Path="src\\Shop.Data\\Shop.Data.csproj" />\n  </Folder>\n'
                    '  <Project Path="tests/Shop.Tests/Shop.Tests.csproj" />\n'
                    '  <Project Path="docs/readme.md" />\n</Solution>\n', encoding="utf-8")
    assert dotnet.solution_projects(slnx) == SLN_PROJECTS


def test_slnx_with_doctype_rejected(tmp_path):
    slnx = tmp_path / "App.slnx"
    slnx.write_text('<!DOCTYPE x [<!ENTITY e "boom">]><Solution><Project Path="&e;.csproj"/></Solution>',
                    encoding="utf-8")
    with pytest.raises(ValueError):
        dotnet.solution_projects(slnx)


def test_project_facts_test_project(tmp_path):
    facts = dotnet.project_facts(APP / "tests" / "Shop.Tests" / "Shop.Tests.csproj")
    assert facts["is_test"] is True
    assert facts["target_frameworks"] == ["net11.0"]
    assert "coverlet.collector" in facts["package_refs"]
    assert facts["sdk"] == "Microsoft.NET.Sdk"
    multi = tmp_path / "Multi.csproj"
    multi.write_text('<Project Sdk="Microsoft.NET.Sdk"><PropertyGroup>'
                     '<TargetFrameworks>net10.0;net11.0</TargetFrameworks></PropertyGroup></Project>',
                     encoding="utf-8")
    facts = dotnet.project_facts(multi)
    assert facts["target_frameworks"] == ["net10.0", "net11.0"]
    assert facts["is_test"] is False


def test_project_facts_old_style_namespace(tmp_path):
    proj = tmp_path / "Old.csproj"
    proj.write_text('<?xml version="1.0"?>\n<Project ToolsVersion="15.0" '
                    'xmlns="http://schemas.microsoft.com/developer/msbuild/2003">'
                    '<PropertyGroup><IsTestProject>true</IsTestProject></PropertyGroup>'
                    '<ItemGroup><PackageReference Include="EntityFramework" Version="6.5.1" /></ItemGroup>'
                    '</Project>', encoding="utf-8")
    facts = dotnet.project_facts(proj)
    assert facts["is_test"] is True
    assert facts["package_refs"] == ["EntityFramework"]
    assert facts["sdk"] is None


def test_project_facts_web_sdk():
    assert dotnet.project_facts(APP / "src" / "Shop.Api" / "Shop.Api.csproj")["sdk"] == "Microsoft.NET.Sdk.Web"


def test_data_access_mapping():
    assert dotnet.data_access(["Microsoft.EntityFrameworkCore.SqlServer", "Dapper", "linq2db",
                               "Microsoft.Data.SqlClient"], ["using System.Data.Linq;"]) == \
        ["ado-net", "dapper", "ef-core", "linq-to-sql", "linq2db"]
    assert dotnet.data_access(["EntityFramework"], []) == ["ef6"]
    assert dotnet.data_access(["Npgsql.EntityFrameworkCore.PostgreSQL"], []) == ["ado-net", "ef-core"]
    assert dotnet.data_access(["Newtonsoft.Json"], ["using System.Linq;"]) == []


def test_migration_tools():
    assert dotnet.migration_tools(["FluentMigrator.Runner", "dbup-sqlserver"], ["src/Data/Migrations"]) == \
        ["dbup", "ef-migrations", "fluentmigrator"]
    assert dotnet.migration_tools(["linq2db.Migrations"], []) == ["linq2db-migrations"]
    assert dotnet.migration_tools([], []) == []


def test_test_project_from_directory_build_props(tmp_path):
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "Directory.Build.props").write_text(
        '<Project><ItemGroup><PackageReference Include="Microsoft.NET.Test.Sdk" /><PackageReference Include="xunit" />'
        '</ItemGroup></Project>')
    proj = tmp_path / "tests" / "Shop.Tests" / "Shop.Tests.csproj"
    proj.parent.mkdir()
    proj.write_text('<Project Sdk="Microsoft.NET.Sdk"><PropertyGroup><TargetFramework>net11.0</TargetFramework>'
                    '</PropertyGroup></Project>')
    assert dotnet.project_facts(proj, root=tmp_path)["is_test"] is True
    assert "xunit" in dotnet.project_facts(proj, root=tmp_path)["package_refs"]


def test_conditional_props_test_setting_uses_project_name(tmp_path):
    (tmp_path / "Directory.Build.props").write_text(
        "<Project><PropertyGroup Condition=\"$(MSBuildProjectName.EndsWith('.Tests'))\">"
        "<IsTestProject>true</IsTestProject></PropertyGroup></Project>")
    for name, expected in (("Shop.Tests", True), ("Shop.Api", False)):
        proj = tmp_path / name / (name + ".csproj")
        proj.parent.mkdir()
        proj.write_text('<Project Sdk="Microsoft.NET.Sdk" />')
        assert dotnet.project_facts(proj, root=tmp_path)["is_test"] is expected, name


def test_mstest_sdk_project_is_test(tmp_path):
    proj = tmp_path / "Shop.Specs.csproj"
    proj.write_text('<Project Sdk="MSTest.Sdk/3.8.2"><PropertyGroup><TargetFramework>net11.0</TargetFramework>'
                    '</PropertyGroup></Project>')
    assert dotnet.project_facts(proj)["is_test"] is True
