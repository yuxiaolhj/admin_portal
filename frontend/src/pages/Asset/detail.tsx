import { useState, useEffect } from 'react';
import { useParams, useSearchParams, useNavigate } from 'react-router-dom';
import { Card, Descriptions, Tag, Button, message, Spin, Result } from 'antd';
import { CheckCircleOutlined, QrcodeOutlined } from '@ant-design/icons';
import { assetApi } from '../../api';
import type { Asset } from '../../api';

export default function AssetDetail() {
  const { id } = useParams<{ id: string }>();
  const [searchParams] = useSearchParams();
  const navigate = useNavigate();
  const [loading, setLoading] = useState(true);
  const [asset, setAsset] = useState<Asset | null>(null);
  const [checkingIn, setCheckingIn] = useState(false);

  // 检测移动端
  const isMobile = /Android|iPhone|iPad|iPod|Mobile/i.test(navigator.userAgent);

  useEffect(() => {
    const fetchAsset = async () => {
      if (!id) return;
      setLoading(true);
      try {
        // eslint-disable-next-line @typescript-eslint/no-explicit-any
        const res: any = await assetApi.getOne(Number(id));
        setAsset(res.data as Asset);
      } catch {
        message.error('获取资产信息失败');
      } finally {
        setLoading(false);
      }
    };
    fetchAsset();
  }, [id]);

  const handleCheckin = async () => {
    if (!asset) return;
    const userId = searchParams.get('user_id') || 'anonymous';
    setCheckingIn(true);
    try {
      const res = await fetch(`/api/asset/${asset.id}/checkin?user_id=${userId}`, {
        method: 'POST',
      });
      const data = await res.json();
      if (data.status === 'success') {
        message.success('盘点确认成功！');
      } else {
        message.error(data.msg || '确认失败');
      }
    } catch {
      message.error('确认失败');
    } finally {
      setCheckingIn(false);
    }
  };

  const statusMap: Record<string, { color: string; text: string }> = {
    normal: { color: 'success', text: '正常使用' },
    repair: { color: 'warning', text: '维修中' },
    scrapped: { color: 'error', text: '已报废' },
    borrowed: { color: 'processing', text: '外借中' },
  };

  if (loading) {
    return (
      <div style={{ display: 'flex', justifyContent: 'center', alignItems: 'center', height: '100vh' }}>
        <Spin size="large" />
      </div>
    );
  }

  if (!asset) {
    return (
      <Result
        status="error"
        title="资产不存在"
        extra={<Button onClick={() => navigate('/asset')}>返回列表</Button>}
      />
    );
  }

  return (
    <div style={{ padding: isMobile ? 8 : 24 }}>
      <Card
        title={
          <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
            <QrcodeOutlined />
            <span>{asset.name}</span>
          </div>
        }
        extra={<Tag color={statusMap[asset.status]?.color}>{statusMap[asset.status]?.text}</Tag>}
      >
        <Descriptions column={isMobile ? 1 : 2} bordered size="small">
          <Descriptions.Item label="资产编码">{asset.code}</Descriptions.Item>
          <Descriptions.Item label="类别">{asset.category}</Descriptions.Item>
          <Descriptions.Item label="购置日期">{asset.purchase_date}</Descriptions.Item>
          <Descriptions.Item label="购置金额">¥{asset.purchase_amount.toLocaleString()}</Descriptions.Item>
          <Descriptions.Item label="当前值">¥{asset.current_value.toLocaleString()}</Descriptions.Item>
          <Descriptions.Item label="使用部门">{asset.location}</Descriptions.Item>
          <Descriptions.Item label="保管人">{asset.custodian || '-'}</Descriptions.Item>
          {asset.specification && (
            <Descriptions.Item label="规格说明" span={2}>{asset.specification}</Descriptions.Item>
          )}
          {asset.remarks && (
            <Descriptions.Item label="备注" span={2}>{asset.remarks}</Descriptions.Item>
          )}
        </Descriptions>

        {/* 移动端显示盘点确认按钮 */}
        {isMobile && (
          <div style={{ marginTop: 24, textAlign: 'center' }}>
            <Button
              type="primary"
              size="large"
              icon={<CheckCircleOutlined />}
              loading={checkingIn}
              onClick={handleCheckin}
              style={{ width: '100%', height: 56 }}
            >
              确认盘点
            </Button>
            <p style={{ marginTop: 8, color: '#999', fontSize: 12 }}>
              点击确认，表示该资产当前位置和使用状态正常
            </p>
          </div>
        )}

        {/* 二维码显示 */}
        {asset.qr_code && (
          <div style={{ marginTop: 24, textAlign: 'center' }}>
            <img
              src={`data:image/png;base64,${asset.qr_code}`}
              alt="资产二维码"
              style={{ width: isMobile ? 180 : 200, height: isMobile ? 180 : 200 }}
            />
            <p style={{ marginTop: 8, color: '#666' }}>扫码查看资产详情</p>
          </div>
        )}
      </Card>

      <Button
        style={{ marginTop: 16 }}
        onClick={() => navigate('/asset')}
      >
        返回列表
      </Button>
    </div>
  );
}