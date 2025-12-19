import { useState, useEffect } from 'react';
import axios from 'axios';
import { FaSearch, FaTrash, FaDownload, FaUpload } from 'react-icons/fa';

const API = "http://localhost:8000";

function App() {
  const [datasets, setDatasets] = useState([]);
  const [currentTable, setCurrentTable] = useState(-1); // -1 代表"所有表格/跨表搜索"
  const [data, setData] = useState([]);
  const [search, setSearch] = useState("");
  const [loading, setLoading] = useState(false);

  // 初始化加载表格列表
  useEffect(() => {
    fetchDatasets();
  }, []);

  // 当表格切换或搜索变化时，加载数据
  useEffect(() => {
    fetchData();
  }, [currentTable, search]);

  const fetchDatasets = async () => {
    try {
      const res = await axios.get(`${API}/datasets/`);
      setDatasets(res.data);
    } catch (err) {
      console.error("无法加载表格列表", err);
    }
  };

  const fetchData = async () => {
    setLoading(true);
    try {
      const res = await axios.get(`${API}/search/`, {
        params: { q: search, dataset_id: currentTable }
      });
      setData(res.data);
    } catch (err) {
      console.error(err);
    }
    setLoading(false);
  };

  const handleUpload = async (e) => {
    const file = e.target.files[0];
    if (!file) return;

    const formData = new FormData();
    formData.append("file", file);

    setLoading(true);

    try {
      await axios.post(`${API}/upload/`, formData);
      alert(`✅ "${file.name}" 上传成功！`);
      fetchDatasets(); // 刷新列表
      // 如果当前是查看所有，或者刚上传的表，可以考虑自动切过去，这里保持不动
    } catch (err) {
      console.error(err);
      const errorMsg = err.response?.data?.detail || "网络或服务器错误";
      alert(`❌ 上传失败: ${errorMsg}`);
    } finally {
      setLoading(false);
      // 关键修复：清空 input，允许重复上传同名文件
      e.target.value = null; 
    }
  };

  const handleExport = () => {
    if (currentTable === -1) return alert("请先选择一个具体的表格才能导出");
    window.location.href = `${API}/export/${currentTable}`;
  };

  const handleDelete = async (id) => {
    if (!confirm("确定删除该表格吗？这将清空该表所有数据。")) return;
    try {
      await axios.delete(`${API}/datasets/${id}`);
      fetchDatasets();
      // 如果删除的是当前选中的表，重置为查看全部
      if (currentTable === id) setCurrentTable(-1);
    } catch (err) {
      alert("删除失败");
    }
  };

  return (
    <div className="container">
      {/* 顶部标题 */}
      <div className="header neu-box">
        <h2 style={{margin:0}}>📊 进化版数据中心</h2>
        <div style={{display:'flex', gap:'10px'}}>
           <label className="neu-btn primary">
              <FaUpload /> 导入 Excel
              <input type="file" hidden accept=".xlsx, .xls" onChange={handleUpload} />
           </label>
        </div>
      </div>

      {/* 控制栏 */}
      <div className="neu-box toolbar">
        {/* 表格选择器 */}
        <select 
          className="neu-btn" 
          value={currentTable} 
          onChange={e => setCurrentTable(Number(e.target.value))}
          style={{minWidth: '150px'}}
        >
          <option value={-1}>🌐 跨表搜索 (全部)</option>
          {datasets.map(ds => (
            <option key={ds.id} value={ds.id}>📄 {ds.name}</option>
          ))}
        </select>

        {/* 搜索框 */}
        <div style={{flex: 1, position: 'relative'}}>
          <input 
            className="neu-input" 
            placeholder="搜索内容 (如: 苹果)..." 
            value={search}
            onChange={e => setSearch(e.target.value)}
          />
          <FaSearch style={{position: 'absolute', right: 15, top: 12, color: '#aaa'}}/>
        </div>

        {/* 导出按钮 */}
        {currentTable !== -1 && (
          <>
            <button className="neu-btn" onClick={handleExport}>
              <FaDownload /> 导出
            </button>
            <button className="neu-btn" style={{color:'red'}} onClick={() => handleDelete(currentTable)}>
              <FaTrash /> 删除
            </button>
          </>
        )}
      </div>

      {/* 数据展示区 */}
      <div className="neu-box">
        {loading ? <p>加载中...</p> : (
          <div style={{overflowX: 'auto'}}>
            {data.length === 0 ? <p style={{textAlign:'center', color:'#999'}}>暂无数据 / 未找到结果</p> : (
              <table>
                <thead>
                  <tr>
                    {/* 动态获取表头：过滤掉系统字段 _id 和 _table */}
                    {data.length > 0 && Object.keys(data[0])
                      .filter(k => k !== '_id' && k !== '_table')
                      .map(key => (
                        <th key={key}>{key}</th>
                      ))
                    }
                  </tr>
                </thead>
                <tbody>
                  {data.map((row, idx) => (
                    <tr key={idx}>
                       {/* 动态渲染数据：过滤掉系统字段 */}
                       {Object.keys(row)
                         .filter(k => k !== '_id' && k !== '_table')
                         .map((key, i) => (
                           <td key={i}>{row[key]}</td>
                         ))
                       }
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </div>
        )}
      </div>
    </div>
  );
}

export default App;