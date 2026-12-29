"""Run the bundled Committee budget and Usage modules with no live AI connection."""

import argparse
import json
from pathlib import Path

from tests.desktop_case import desktop_case

_LOCAL = {"provider": "llama", "local": True, "model": "sample-local"}
_CLOUD = {"provider": "openai", "local": False, "model": "sample-cloud"}


def fixture(ui):
    if ui.js("!!document.getElementById('rail')"):
        ui.click("#rail [data-screen=chat]")
    ui.click("#sidebar [data-screen=usage]")
    ui.wait("document.querySelector('.us-blank')")
    # Use the actual provider catalog and renderer. No test helpers ship in the application.
    providers = json.dumps(ui.app.dispatch("state", {})["providers"])
    ui.js(
        """{
      const root=document.getElementById("usage");
      const state={providers:"""
        + providers
        + """};
      const provider=id=>state.providers.find(p=>p.id===id);
      Promise.all(["usage","budget"].map(name=>
          import(new URL("/"+name+".js",document.baseURI).href)
      )).then(([usageModule,budgetModule])=>{
          window.rates=usageModule.initUsage({root,active:()=>"committee",provider,state});
          window.guard=budgetModule.initBudget({state,provider,usage:rates});
          function show(){ root.replaceChildren(guard.button(show)); }
          show();
      });
    }"""
    )
    ui.wait("document.querySelector('#cm-budget')")


def approve(ui, members, new=False, confirm=None):
    calls = [{"member": m, "prompt": "☀"} for m in members]
    ui.js(
        "window.approved=null;guard.approve("
        + json.dumps(calls)
        + ","
        + json.dumps(new)
        + ").then(ok=>window.approved=ok)"
    )
    if confirm is not None:
        ui.wait(
            "document.querySelector('#dialog').open && document.querySelector('#dialogtitle').textContent==='Review round budget'"
        )
        ui.click("#dialogactions " + (".primary" if confirm else ".secondary"))
    ui.wait("window.approved!==null")
    return ui.js("window.approved")


def commit(ui, new):
    return ui.js(
        "(()=>{try {guard.commit(" + json.dumps(new) + ");return true}catch{return false}})()"
    )


def check_budget(ui):
    fixture(ui)
    assert ui.js("guard.summary()") == "Round limit off"
    assert approve(ui, [_CLOUD], new=True)
    assert commit(ui, True)
    ui.click("#cm-budget")
    ui.click("#cm-budget-enabled")
    ui.write("#cm-budget-limit", "0.010246")
    ui.write("#cm-budget-in-openai", "1")
    ui.write("#cm-budget-out-openai", "1")
    ui.capture("committee-budget")
    ui.write("#cm-budget-out-openai", "")
    ui.click("#dialogactions .primary")
    assert ui.js("document.querySelector('#dialog').open")
    assert ui.js("rates.getRate('OpenAI')===null")
    ui.write("#cm-budget-out-openai", "1")
    ui.click("#dialogactions .primary")
    assert ui.js("rates.getRate('OpenAI').input") == 1
    ui.js("rates.getRate('OpenAI').input=5")
    assert ui.js("rates.getRate('OpenAI').input") == 1
    assert not approve(ui, [_CLOUD])  # Earlier cloud calls were uncapped.
    assert not approve(ui, [_CLOUD], new=True, confirm=False)
    assert not commit(ui, True)
    assert approve(ui, [_CLOUD, _LOCAL], new=True, confirm=True)
    assert ui.js("guard.summary().includes('Start a new round')")
    # Simulate declining the actual send. A later review replaces the pending amount.
    assert approve(ui, [_CLOUD], new=True, confirm=True)
    assert commit(ui, True)
    assert not commit(ui, True)
    assert ui.js("guard.summary()") == "$0.005123 of $0.010246 reserved"
    # The three-byte prompt reserves 1,027 input tokens and 4,096 output tokens.
    assert approve(ui, [_CLOUD], confirm=True)
    assert commit(ui, False)
    assert ui.js("guard.summary()") == "$0.010246 of $0.010246 reserved"
    assert not approve(ui, [_CLOUD])
    assert approve(ui, [_LOCAL])
    assert commit(ui, False)
    assert not approve(ui, [_CLOUD, _CLOUD, _CLOUD], new=True)
    assert approve(ui, [_CLOUD, _CLOUD], new=True, confirm=True)
    assert commit(ui, True)
    assert ui.js("guard.summary()") == "$0.010246 of $0.010246 reserved"
    assert approve(ui, [_CLOUD], new=True, confirm=True)
    ui.js("rates.setRate('OpenAI',{input:2,output:1})")
    assert not commit(ui, True)
    ui.js("rates.setRate('OpenAI',{input:0,output:1})")
    assert not approve(ui, [_CLOUD], new=True)
    assert ui.js(
        "(()=>{try{rates.setRate('OpenAI',{input:NaN,output:1});return false}catch{return true}})()"
    )
    ui.js("rates.setRate('OpenAI',null)")
    assert not approve(ui, [_CLOUD, _LOCAL], new=True)
    ui.window.resize(720, 580)
    ui.wait("window.innerWidth<800")
    ui.click("#cm-budget")
    ui.capture("committee-budget-small")
    ui.write("#cm-budget-limit", "0.0000001")
    ui.click("#dialogactions .primary")
    assert ui.js("document.querySelector('#dialog').open")
    ui.write("#cm-budget-limit", "0")
    ui.write("#cm-budget-in-openai", "0.25")
    ui.write("#cm-budget-out-openai", "0.25")
    assert ui.js(
        "document.querySelector('#dialogbody').scrollWidth<=document.querySelector('#dialogbody').clientWidth+1"
    )
    ui.click("#dialogactions .primary")
    assert not approve(ui, [_CLOUD], new=True)
    assert approve(ui, [_LOCAL], new=True)
    assert commit(ui, True)
    assert ui.js("guard.summary()") == "$0.00 of $0.00 reserved"
    ui.js("guard.clearSession(); rates.clearSession()")
    assert ui.js("guard.summary()") == "Round limit off"
    assert ui.js("rates.getRate('OpenAI')===null")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--capture", type=Path)
    with desktop_case(capture_dir=parser.parse_args().capture) as ui:
        check_budget(ui)
    print("Committee budget checks passed.")
