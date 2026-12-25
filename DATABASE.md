# 数据库与接口

实际字段、索引、约束见 booking/models.py。使用 MySQL InnoDB / utf8mb4_bin / READ COMMITTED，时间统一存 UTC，业务显示 Asia/Shanghai。Django 管理员与普通顾客分离。

|表|用途与关键约束|
|---|---|
|booking_customer|手机号和 OpenID 分别唯一；自定义用户名、会员、默认联系地址和首次支付确认时间|
|booking_token|14 天不透明会话只存摘要，退出或再次登录吊销|
|booking_challenge|每手机号一个随机请求流水号（复用 digest 字段）与微信身份摘要，5 分钟、最多 5 次，验证码由阿里云生成核验|
|booking_quota|手机号、微信、IP、总量等原子限频窗口，不存原始 IP|
|booking_service|服务编号与小程序一致，单价 DECIMAL 元、时长与上下架|
|booking_staff|技师编号、名字、接单开关；行锁串行化预约检查|
|booking_coupon|仅首单，活动规则及可选客户外键；是否可用按首付记录、门槛与时间计算|
|booking_order|用户、项目、技师、券外键；商户单号主键；用户+请求号唯一；微信交易号唯一；价格、券、地址、联系和时间快照。总额以整数分为准|
|booking_receipt|每个订单至多一次支付确认，记录最先确认的途径，回调先到才有通知 ID|
|auth_* / django_*|后台权限、会话、管理变更日志、迁移等|

首单判断和新订单创建共用 Customer 行锁。预约按左闭右开区间检查，服务前至少 60 分钟，未来含今天 7 天，09:00–21:00 整半小时开始，不跨午夜。已关闭的订单不占用。定时任务在外部支付结果不明时保持待付并记录错误。

## API

全部使用 HTTPS。除健康检查、项目列表、发短信、登录与微信回调外，必须使用 Authorization: Bearer <token>。POST 用 application/json。前缀 `/api`，无尾斜杠。错误为非 2xx 和 message，通知除外。

|调用|说明|
|---|---|
|GET /health、GET /catalog|数据库连接、上架目录|
|POST /sms|phone、wxCode；获取验证码|
|POST /login、POST /logout|phone、code、新 wxCode；退出用 token|
|GET/POST /profile、POST /member|资料读写、免费入会|
|GET /busy?staffId=t01|仅时间段，不含其他客户资料|
|POST /preview|serviceId、quantity；返回服务快照、会员、可选券和每个报价|
|GET /orders?page=1|每页 20 个本人订单|
|POST /orders|requestId、serviceId、staffId、quantity、address、start（毫秒）、note、couponId 或 null、expectedCents|
|POST /orders/{id}/pay、/sync、/cancel|发起支付、查单、未付取消|
|POST /pay/notify|微信支付验签、解密、校验交易主体与金额、幂等确认|

普通直连商户 APIv3 参考：https://pay.wechatpay.cn/doc/v3/merchant/4012791911 、https://pay.wechatpay.cn/doc/v3/merchant/4013053249 。阿里云：https://help.aliyun.com/zh/pnvs/developer-reference/the-server-integration-1 。Django：https://docs.djangoproject.com/en/5.2/howto/deployment/checklist/ 。
