from uuid import uuid4
import psycopg
import pytest
from test_billing_credits import MIGRATION, db, owner, server, wallet
from test_apple_billing_database import migrate
from src.requests.minifig import Design, decode, paint


def test_sticker_overlay_preserves_existing_design():
    def plan(color, end):
        return Design.model_validate({"stickers":[{"panel":"chest","mode":"overlay","marks":[
            {"shape":"polygon","color":color,"points":[[0,0],[end,0],[end,end],[0,end]],"width":1}]}]})
    first = paint(plan("#ff0000", 100), {})
    second = paint(plan("#0000ff", 50), first)
    image = decode(second["chest"])
    assert image.getpixel((10, 10)) == (0, 0, 255, 255)
    assert image.getpixel((500, 500)) == (255, 0, 0, 255)
    assert first != second


def test_paid_revision_replay_and_insufficient_balance(db):
    migrate(db)
    db.execute((MIGRATION.parent / '20261211000000_minifig_edits.sql').read_text())
    uid = owner(db)
    db.execute('UPDATE billing_accounts SET monthly_remaining=4, apple_remaining=6')
    sql = "select commit_minifig_edit(%s,true,%s,'{}','Test',null)"
    key = str(uuid4())
    for _ in range(2):
        db.execute(sql,(uid,key))
    assert wallet(db,uid)['monthly_remaining'] == wallet(db,uid)['apple_remaining'] == 0
    assert db.execute("select sum(amount) as net from billing_credit_history where kind='minifig_edit'").fetchone()['net'] == -10
    with pytest.raises(psycopg.errors.RaiseException, match='BB_CREDITS_EXHAUSTED'):
        db.execute(sql,(uid,str(uuid4())))
    assert db.execute('select count(*) as n from minifig_edits').fetchone()['n'] == 1
