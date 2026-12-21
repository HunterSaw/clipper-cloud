import pytest
from test_integration import database
from accounts import db,issue,restore,renew
from billing import create_order,activate,check_xml
import plans
from source import validate_duration
from engine import candidates


@pytest.mark.parametrize('duration',[.1,1,10,29,30,60,3599,3600])
def test_accepted_duration(duration):
    assert validate_duration(duration)==duration


@pytest.mark.parametrize('duration',[0,-1,3600.1,float('nan'),float('inf'),None])
def test_rejected_duration(duration):
    with pytest.raises(ValueError):
        validate_duration(duration)


@pytest.mark.parametrize('duration',[.1,1,10,29,30,45])
def test_short_clip(duration):
    assert candidates([(0,duration,'Hello')],duration,[-40]*60)==[(0,duration,'Hello',0)]


def test_catalog_and_assignment(database):
    url=database
    assert plans.current(url,'member')['key']=='free'
    assert next(p for p in plans.catalog(url,'member') if p['key']=='pro_plus')['price_rub'] is None
    with pytest.raises(ValueError):
        plans.configure(url,'member','password1234','pro_plus',300,30,12,True,'test price','bad')
    plans.configure(url,'owner','password1234','pro_plus',300,30,12,True,'test price','cfg1')
    plans.assign(url,'owner','password1234','member','pro_plus',7,'test grant','grant1')
    assert plans.current(url,'member')['max_batch']==12
    assert plans.current(url,'member')['name']=='PRO+'
    with pytest.raises(ValueError):
        plans.assign(url,'owner','password1234','member','pro_plus',7,'test grant','grant1')
    with pytest.raises(ValueError):
        plans.assign(url,'owner','password1234','owner','free',7,'test grant','grant2')


def test_price_snapshot_and_activation(database):
    url=database
    plans.configure(url,'owner','password1234','pro_plus',300,30,12,True,'test price','cfg1')
    create_order(url,'member','pro_plus')
    with db(url) as c:
        oid,pid=c.execute("SELECT oid,pid FROM studio_orders WHERE uname='member'").fetchone()
    plans.configure(url,'owner','password1234','pro_plus',500,7,8,False,'test price','cfg2')
    assert activate(url,'member',oid,pid)
    assert not activate(url,'member',oid,pid)
    assert plans.current(url,'member')['max_batch']==12
    with db(url) as c:
        assert c.execute("SELECT amount_rub FROM studio_payments WHERE uname='member'").fetchone()[0]==300
    with pytest.raises(ValueError):
        create_order(url,'member','pro')


def test_session_refresh_and_expiry(database):
    url=database
    token=issue(url,'member')
    assert not renew(url,token)
    with db(url) as c:
        c.execute("UPDATE studio_sessions SET expires=now()+interval '1 day'")
    assert renew(url,token)
    assert restore(url,token)=='member'
    with db(url) as c:
        c.execute("UPDATE studio_sessions SET expires=now()-interval '1 day'")
    assert not renew(url,token) and not restore(url,token)


def test_xml_amount():
    xml=b'<Response><Result><Code>0</Code></Result><State><Code>100</Code></State><Info><OutSum>300.00</OutSum></Info><UserFields><Field><Name>Shp_order</Name><Value>testorder</Value></Field></UserFields></Response>'
    assert check_xml(xml,'testorder',300)=='paid'
    with pytest.raises(ValueError):
        check_xml(xml,'testorder',100)
