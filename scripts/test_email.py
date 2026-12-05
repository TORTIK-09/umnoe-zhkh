import sys
sys.path.insert(0, 'core')
sys.path.insert(0, '.')
from domovoy.real import letters as L
print('common_box:', L.common_box())
print('email_for:', L.email_for('Балтийский округ'))
print('municipalities:', L.municipalities())