import io,sys
import pytest
from defusedxml import ElementTree as E
from defusedxml.common import ParseBudget,ParseBudgetExceeded
class Target:
 def __init__(self):self.events=[]
 def start(self,t,a):self.events.append(('start',t,a))
 def end(self,t):self.events.append(('end',t))
 def data(self,t):self.events.append(('data',t))
 def close(self):return self.events
@pytest.mark.parametrize('step',[1,2,3,7,100])
def test_utf8_and_entity_accounting(step):
 x='<r>é&amp;😀</r>'.encode();p=E.XMLParser(budget=ParseBudget(max_text_chars=3))
 for i in range(0,len(x),step):p.feed(x[i:i+step])
 assert p.close().text=='é&😀'
@pytest.mark.parametrize('entry',['parse','fromstring','feed'])
def test_limits_match_across_entries(entry):
 x=b'<r><a/></r>';budget=ParseBudget(max_elements=1)
 with pytest.raises(ParseBudgetExceeded):
  if entry=='parse':E.parse(io.BytesIO(x),budget=budget)
  elif entry=='fromstring':E.fromstring(x,budget=budget)
  else:p=E.XMLParser(budget=budget);p.feed(x);p.close()
def test_no_bad_start_reaches_target():
 t=Target();p=E.XMLParser(target=t,budget=ParseBudget(max_depth=1))
 with pytest.raises(ParseBudgetExceeded):p.feed('<r><bad/></r>')
 assert [v[1] for v in t.events if v[0]=='start']==['r']
def test_failure_is_sticky():
 t=Target();p=E.XMLParser(target=t,budget=ParseBudget(max_text_chars=1))
 with pytest.raises(ParseBudgetExceeded):p.feed('<r>secret</r>')
 count=len(t.events)
 for method,arg in [(p.feed,'x'),(p.close,None)]:
  with pytest.raises(ParseBudgetExceeded):method(arg) if arg is not None else method()
 assert count==len(t.events)
def test_independent_reused_budget():
 b=ParseBudget(max_elements=1)
 assert E.fromstring('<a/>',budget=b).tag=='a'
 assert E.fromstring('<b/>',budget=b).tag=='b'
def test_attribute_decoding_exact():
 E.fromstring('<r a="é&amp;"/>',budget=ParseBudget(max_attribute_chars=3))
 with pytest.raises(ParseBudgetExceeded):E.fromstring('<r a="é&amp;"/>',budget=ParseBudget(max_attribute_chars=2))
def test_secret_not_in_exception_message():
 with pytest.raises(ParseBudgetExceeded) as e:E.fromstring('<r>VERY_SECRET_BODY</r>',budget=ParseBudget(max_text_chars=1))
 assert 'VERY_SECRET_BODY' not in str(e.value)
def test_dtd_still_forbidden():
 from defusedxml.common import DTDForbidden
 with pytest.raises(DTDForbidden):E.fromstring('<!DOCTYPE r><r/>',forbid_dtd=True,budget=ParseBudget(max_elements=3))
def test_target_without_data_still_has_text_budget():
 class T:
  def start(self,t,a):pass
  def end(self,t):pass
  def close(self):return None
 p=E.XMLParser(target=T(),budget=ParseBudget(max_text_chars=1))
 with pytest.raises(ParseBudgetExceeded):p.feed('<r>abcdef</r>');p.close()
def test_target_without_start_still_has_element_budget():
 class T:
  def data(self,t):pass
  def close(self):return None
 p=E.XMLParser(target=T(),budget=ParseBudget(max_elements=1))
 with pytest.raises(ParseBudgetExceeded):p.feed('<r><child/></r>');p.close()
