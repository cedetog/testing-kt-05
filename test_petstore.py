from os import environ

import allure
import pytest
import requests

from petstore import BaseRequest, cases, cleanup, new_record, prepare, request_plan, validate


def selected():
    scope=environ.get("QA_SCOPE","kt3")
    kt3={"user-create","user-get","user-replace","user-delete",
         "store-create","store-get","store-inventory","store-delete"}
    return [case for case in cases() if scope!="kt3" or (case.normal and case.operation in kt3)]


@pytest.fixture(scope="session")
def browser_page():
    if environ.get("PETSTORE_TRANSPORT","chrome")=="requests":
        yield None
        return
    from playwright.sync_api import sync_playwright
    with sync_playwright() as runtime:
        browser=runtime.chromium.launch(channel="chrome")
        page=browser.new_page()
        page.goto("https://petstore.swagger.io/",wait_until="domcontentloaded",timeout=20000)
        yield page
        browser.close()


@pytest.fixture
def api(browser_page):
    client=BaseRequest(browser_page=browser_page)
    yield client
    client.close()


@pytest.mark.parametrize("case",selected(),ids=lambda c:f"{c.operation}-{'positive' if c.normal else 'negative'}")
def test_contract(api,case):
    allure.dynamic.feature(case.entity)
    allure.dynamic.story(case.operation)
    allure.dynamic.severity(allure.severity_level.CRITICAL if case.operation.endswith(("-login","-create")) else allure.severity_level.NORMAL)
    token,alias=new_record()
    prepare(api,case,token,alias)
    try:
        path,kwargs=request_plan(case,token,alias)
        with allure.step(f"{case.method} {case.path}"):
            response=api.request(case.method,path,**kwargs)
            allure.attach(f"HTTP {response.status_code}; {response.qa_ms} ms\nContent-Type: {response.headers.get('Content-Type','')}",
                          name="Ответ сервиса",attachment_type=allure.attachment_type.TEXT)
            validate(case,response,token,alias)
    finally:
        try:
            cleanup(api,case,token,alias)
        except Exception as error:
            allure.attach(type(error).__name__,name="Ошибка очистки",attachment_type=allure.attachment_type.TEXT)
