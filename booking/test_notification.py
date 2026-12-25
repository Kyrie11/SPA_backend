from unittest.mock import patch
import time,base64,os,json
from cryptography.hazmat.primitives.asymmetric import rsa,padding
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.exceptions import InvalidSignature
from django.test import SimpleTestCase
from . import wechat

class NotificationProtocolTest(SimpleTestCase):
    def test_local_roundtrip(self):
        # 一次性离线测试密钥，不读生产配置，不调用微信。
        platform=rsa.generate_private_key(public_exponent=65537,key_size=2048)
        api_key=os.urandom(16).hex();nonce='0123456789ab';aad='transaction'
        data={'trade_state':'SUCCESS','out_trade_no':'SH'+'A'*28}
        ciphertext=AESGCM(api_key.encode()).encrypt(nonce.encode(),json.dumps(data).encode(),aad.encode())
        body=json.dumps(dict(id='test-id',event_type='TRANSACTION.SUCCESS',resource=dict(original_type='transaction',algorithm='AEAD_AES_256_GCM',nonce=nonce,associated_data=aad,ciphertext=base64.b64encode(ciphertext).decode()))).encode()
        stamp=str(int(time.time()));message=(stamp+'\nxyz\n').encode()+body+b'\n'
        sig=platform.sign(message,padding.PKCS1v15(),hashes.SHA256())
        h={'Wechatpay-Timestamp':stamp,'Wechatpay-Nonce':'xyz','Wechatpay-Signature':base64.b64encode(sig).decode(),'Wechatpay-Serial':'PUB_KEY_ID_TEST'}
        with patch.dict(os.environ,WX_PUBLIC_ID='PUB_KEY_ID_TEST',WX_V3_KEY=api_key),patch.object(wechat,'keys',return_value=(None,platform.public_key())):
            self.assertEqual(wechat.notification(h,body),('test-id',data))
            with self.assertRaises(InvalidSignature):wechat.notification(h,body+b' ')
            with self.assertRaises(ValueError):wechat.notification(dict(h,**{'Wechatpay-Serial':'other'}),body)
            with self.assertRaises(ValueError):wechat.notification(dict(h,**{'Wechatpay-Timestamp':'1'}),body)
