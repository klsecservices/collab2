<template>
  <div>
    <h2>Requests to {{ domain.name }}
      <button @click="copyAccessKey()" :title="accessKeyTooltip" class="icon-btn">
        <span class="material-icons">share</span>
        <span v-if="showAccessKeyTooltip" class="tooltip">Copied!</span>
      </button>
      <button @click="copyDomain()" :title="domainTooltip" class="icon-btn">
        <span class="material-icons">content_copy</span>
        <span v-if="showDomainTooltip" class="tooltip">Copied!</span>
      </button>
    </h2>
    
    <!-- Main toolbar -->
    <div class="main-toolbar">
      <!-- Domain actions -->
      <div class="toolbar-group">
        <button @click="editPaths" class="toolbar-btn" title="Edit custom HTTP responses">
          <span class="material-icons">code</span>
          <span class="btn-text">HTTP Responses</span>
        </button>
        <button @click="editDnsRecords" class="toolbar-btn" title="Edit DNS records">
          <span class="material-icons">dns</span>
          <span class="btn-text">DNS Records</span>
        </button>
      </div>
      
      <div class="toolbar-separator"></div>
      
      <!-- View mode toggle -->
      <div class="toolbar-group">
        <button 
          @click="switchToLiveMode" 
          :class="{ active: viewMode === 'live' }"
          class="mode-btn"
        >
          Live Feed
          <span v-if="newRequestsCount > 0 && isLivePaused" class="badge">
            {{ newRequestsCount }}
          </span>
        </button>
        <button 
          @click="switchToArchiveMode" 
          :class="{ active: viewMode === 'archive' }"
          class="mode-btn"
        >
          Archive
        </button>
      </div>
      
      <div class="toolbar-separator"></div>
      
      <!-- Type filters -->
      <div class="toolbar-group">
        <button 
          @click="toggleHttp" 
          :class="{ active: showHttp }"
          class="toggle-btn"
          title="Toggle HTTP requests"
        >
          HTTP {{ showHttp ? '✓' : '✗' }}
        </button>
        <button 
          @click="toggleDns" 
          :class="{ active: showDns }"
          class="toggle-btn"
          title="Toggle DNS requests"
        >
          DNS {{ showDns ? '✓' : '✗' }}
        </button>
        <button 
          @click="toggleSmtp" 
          :class="{ active: showSmtp }"
          class="toggle-btn"
          title="Toggle SMTP requests"
        >
          SMTP {{ showSmtp ? '✓' : '✗' }}
        </button>
      </div>
    </div>

    <!-- Live Feed controls -->
    <div v-if="viewMode === 'live'" class="live-controls">
      <button 
        @click="toggleLivePause"
        class="live-btn"
        :class="{ 'active': !isLivePaused }"
      >
        <span class="material-icons">{{ isLivePaused ? 'pause_circle' : 'fiber_manual_record' }}</span>
        <span class="btn-text">Live</span>
      </button>
      <span class="info">Showing {{ liveRequestsCount }} / {{ liveFeedLimit }} requests</span>
    </div>

    <!-- Archive controls -->
    <div v-if="viewMode === 'archive'" class="archive-controls">
      <div class="search-section">
        <input 
          v-model="archiveSearchQuery" 
          @input="performArchiveSearch"
          placeholder="Search requests..."
          type="search"
          class="search-input"
        />
      </div>
      <div class="pagination-section">
        <button @click="prevPage" :disabled="archivePage === 1 || archiveLoading">Previous</button>
        <span>Page</span>
        <input 
          type="number" 
          v-model.number="archivePageInput" 
          @keyup.enter="goToPage"
          @blur="goToPage"
          :min="1" 
          class="page-input"
          :disabled="archiveLoading"
        />
        <button @click="nextPage" :disabled="!archiveHasMore || archiveLoading">Next</button>
      </div>
    </div>

    <div class="filter-section" v-if="viewMode === 'live'">
      <label for="pattern-select">Filter by pattern:</label>
      <select id="pattern-select" v-model="selectedPatternId" @change="filterByPattern">
        <option :value="null">All requests</option>
        <option v-for="pattern in patterns" :key="pattern.id" :value="pattern.id">
          {{ pattern.pattern }} (Priority: {{ pattern.priority }})
        </option>
      </select>
    </div>
 
   <div class="requests-container">
      <ul class="request-list" v-if="!archiveLoading">
        <li 
          v-for="request in filteredRequests" 
          :key="request.id" 
          @click="selectRequest(request)"
          :class="{ 'pinned': pinnedRequests.has(request.id), 'selected': selectedRequestId === request.id }"
        >
          <button 
            @click.stop="togglePin(request)"
            class="pin-btn"
            :class="{ 'pinned': pinnedRequests.has(request.id) }"
            :title="pinnedRequests.has(request.id) ? 'Unpin' : 'Pin'"
          >
            <span class="material-icons">push_pin</span>
          </button>
          <span 
            class="method" 
            :data-method="request.displayMethod" 
            :class="{ 'dns-method': request.type === 'dns', 'smtp-method': request.type === 'smtp' }"
          >{{ request.displayMethod }}</span>
          <span class="path">{{ request.displayPath }}</span>
          <span class="datetime">{{ request.datetime }}</span>
          <span class="ip">{{ request.ip }}</span>
        </li>
      </ul>
      <div v-if="archiveLoading" class="loading">Loading...</div>
      <div class="request-details" v-if="selectedRequest">
        <h3>Request details</h3>
        <template v-if="selectedRequest.type === 'http'">
          <p><strong>Method:</strong> {{ selectedRequest.method }}</p>
          <p><strong>Path:</strong> {{ selectedRequest.path }}</p>
          <p><strong>Timestamp:</strong> {{ selectedRequest.datetime }}</p>
          <p><strong>IP:</strong> {{ selectedRequest.ip }}</p>
          <h4>Raw request</h4>
          <pre class="message-content">{{ selectedRequest.raw }}</pre>
        </template>
        <template v-else-if="selectedRequest.type === 'dns'">
          <p><strong>Question Name:</strong> {{ selectedRequest.qname }}</p>
          <p><strong>Question Type:</strong> {{ selectedRequest.qtype }}</p>
          <p><strong>Timestamp:</strong> {{ selectedRequest.datetime }}</p>
          <p><strong>IP:</strong> {{ selectedRequest.ip }}</p>
        </template>
        <template v-else-if="selectedRequest.type === 'smtp'">
          <p><strong>From:</strong> {{ selectedRequest.from }}</p>
          <p><strong>To:</strong> {{ selectedRequest.to }}</p>
          <p><strong>Timestamp:</strong> {{ selectedRequest.datetime }}</p>
          <p><strong>IP:</strong> {{ selectedRequest.ip }}</p>
          <h4>Raw message</h4>
          <div class="message-container">
            <div class="message-header">
              <div class="message-actions">
                <button @click="downloadRawMessage" :title="downloadTooltip" class="action-btn">
                  <span class="material-icons">download</span>
                </button>
                <button @click="copyMessageContent()" :title="messageCopyTooltip" class="action-btn">
                  <span class="material-icons">content_copy</span>
                  <span v-if="showMessageCopyTooltip" class="tooltip">Copied!</span>
                </button>
              </div>
            </div>
            <pre class="message-content">{{ selectedRequest.data }}</pre>
          </div>
        </template>
      </div>
    </div>
  </div>
</template>

<script setup>
import { ref, onMounted, onUnmounted, computed, watch } from 'vue';
import { useRouter } from 'vue-router';
import { useDomainStore } from '../stores/domainStore';
import { showSuccess, showError, showWarning, showInfo } from '../stores/notifications';

const store = useDomainStore();
const router = useRouter();
const selectedRequest = ref(null);
const selectedRequestId = ref(null);
const requests = ref([]);
const dnsRequests = ref([]);
const smtpRequests = ref([]);
const patterns = ref([]);
const selectedPatternId = ref(null);
const domain = store.getDomain(parseInt(router.currentRoute.value.params.id));

// View modes
const viewMode = ref('live'); // 'live' | 'archive'

// Live Feed mode
const liveFeedLimit = ref(100);
const isLivePaused = ref(false);
const pinnedRequests = ref(new Set());
const pinnedRequestsData = ref(new Map());

const getStorageKey = () => {
  const domainId = router.currentRoute.value.params.id;
  if (!domainId) {
    return null;
  }
  return `pinnedRequests_${domainId}`;
};

const savePinnedRequests = () => {
  const storageKey = getStorageKey();
  if (!storageKey) {
    return;
  }
  
  try {
    const data = {
      pinnedIds: Array.from(pinnedRequests.value),
      pinnedData: Object.fromEntries(pinnedRequestsData.value)
    };
    localStorage.setItem(storageKey, JSON.stringify(data));
  } catch (error) {
    console.error('Failed to save pinned requests to localStorage:', error);
  }
};

const loadPinnedRequests = () => {
  pinnedRequests.value = new Set();
  pinnedRequestsData.value = new Map();
  
  const storageKey = getStorageKey();
  if (!storageKey) {
    return;
  }
  
  try {
    const stored = localStorage.getItem(storageKey);
    if (stored) {
      const data = JSON.parse(stored);
      pinnedRequests.value = new Set(data.pinnedIds || []);
      pinnedRequestsData.value = new Map(Object.entries(data.pinnedData || {}));
    }
  } catch (error) {
    console.error('Failed to load pinned requests from localStorage:', error);
  }
};
const newRequestsCount = ref(0);

// Archive mode
const archivePage = ref(1);
const archivePageInput = ref(1);
const archivePageSize = ref(50);
const archiveHasMore = ref(false);
const archiveSearchQuery = ref('');
const archiveLoading = ref(false);
const liveFetchInFlight = ref(false);
let liveAbort = null;
const typePrimed = { http: false, dns: false, smtp: false };

const resetTypePrimed = () => {
  typePrimed.http = false;
  typePrimed.dns = false;
  typePrimed.smtp = false;
};

const apiPost = (path, body, signal) =>
  fetch(path, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
    signal,
  });

// Common
const lastUpdate = ref(null);
const intervalId = ref(null);

// Tooltip states
const showAccessKeyTooltip = ref(false);
const showDomainTooltip = ref(false);
const showMessageCopyTooltip = ref(false);
const accessKeyTooltip = ref('Copy access key');
const domainTooltip = ref('Copy domain');
const messageCopyTooltip = ref('Copy message content');
const downloadTooltip = ref('Download message');

const showHttp = ref(true);
const showDns = ref(true);
const showSmtp = ref(true);

const sortedRequests = computed(() => {
  const allRequests = [
    ...requests.value.map(req => ({
      ...req,
      type: 'http',
      displayMethod: req.method,
      displayPath: req.path,
      id: `http_${req.timestamp}_${req.method}_${req.path}_${req.ip}`
    })),
    ...dnsRequests.value.map(req => ({
      ...req,
      type: 'dns',
      displayMethod: 'DNS',
      displayPath: req.qname + ' (' + req.qtype + ')',
      id: `dns_${req.timestamp}_${req.qname}_${req.qtype}_${req.ip}`
    })),
    ...smtpRequests.value.map(req => ({
      ...req,
      type: 'smtp',
      displayMethod: 'SMTP',
      displayPath: req.from + ' -> ' + req.to,
      id: `smtp_${req.timestamp}_${req.from}_${req.to}_${req.ip}`
    }))
  ];
  
  const uniqueRequests = allRequests.filter((request, index, self) => 
    index === self.findIndex(r => r.id === request.id)
  );
  
  const pinned = uniqueRequests.filter(r => pinnedRequests.value.has(r.id));
  const unpinned = uniqueRequests.filter(r => !pinnedRequests.value.has(r.id));
  
  const sortByTimestamp = (a, b) => {
    const dateA = new Date(a.datetime).getTime();
    const dateB = new Date(b.datetime).getTime();
    return dateB - dateA;
  };
  
  pinned.sort(sortByTimestamp);
  unpinned.sort(sortByTimestamp);
  
  return [...pinned, ...unpinned];
});

const liveRequestsCount = computed(() => {
  return sortedRequests.value.length;
});

const filteredRequests = computed(() => {
  let filtered = sortedRequests.value.filter(request => {
    if (showHttp.value && showDns.value && showSmtp.value) {
      return true;
    }
    if (showHttp.value && request.type === 'http') {
      return true;
    }
    if (showDns.value && request.type === 'dns') {
      return true;
    }
    if (showSmtp.value && request.type === 'smtp') {
      return true;
    }
    return false;
  });
  
  if (viewMode.value === 'live') {
    filtered = trimLiveFeed(filtered);
  }
  
  return filtered;
});

const fetchPatterns = async () => {
  try {
    if (!domain) {
      showError({
        title: 'Domain not found',
      });
      return;
    }
    const response = await fetch('/api/getPatterns', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ accessKey: domain.accessKey })
    });
    if (!response.ok) {
      showError({
        title: 'Fetch error /api/getPatterns',
      });
      return;
    }
    const data = await response.json();
    patterns.value = data.map(pattern => ({
      id: pattern.id,
      pattern: pattern.pattern,
      priority: pattern.priority
    }));
  } catch (error) {
    showError({
      title: 'Fetch patterns error'
    });
  }
};

// UTF-8 version of atob
function atou(str) {
    return decodeURIComponent(escape(window.atob(str)));
}

const processHttpRequest = (request) => ({
  mongoId: request.id,
  method: request.method,
  path: request.path,
  raw: request.rawrequest ? atou(request.rawrequest) : '',
  datetime: new Date(request.timestamp * 1000).toLocaleString(),
  ip: request.userip,
  timestamp: request.timestamp,
});

const processDnsRequest = (request) => ({
  mongoId: request.id,
  qname: request.qname,
  qtype: request.qtype,
  datetime: new Date(request.timestamp * 1000).toLocaleString(),
  ip: request.userip,
  timestamp: request.timestamp,
});

const processSmtpRequest = (request) => ({
  mongoId: request.id,
  from: request.from,
  to: request.to,
  data: request.data ? atou(request.data) : '',
  datetime: new Date(request.timestamp * 1000).toLocaleString(),
  ip: request.userip,
  timestamp: request.timestamp,
});

const trimLiveFeed = (requestsList) => {
  if (requestsList.length <= liveFeedLimit.value) {
    return requestsList;
  }
  
  const pinned = requestsList.filter(r => pinnedRequests.value.has(r.id));
  const unpinned = requestsList.filter(r => !pinnedRequests.value.has(r.id));
  
  const keepCount = liveFeedLimit.value - pinned.length;
  const toKeep = [
    ...pinned,
    ...unpinned.slice(0, Math.max(0, keepCount))
  ];
  
  return toKeep;
};

const buildLiveBody = (type, extra = {}) => {
  const body = {
    accessKey: domain.accessKey,
    sort: 'desc',
    limit: liveFeedLimit.value,
    ...extra,
  };
  if (type === 'http' && selectedPatternId.value !== null) {
    body.patternId = selectedPatternId.value;
  }
  if (lastUpdate.value !== null && typePrimed[type]) {
    body.after = lastUpdate.value;
  }
  return body;
};

const mergePinned = (existing, incoming, idFn) => {
  const pinned = existing.filter(r => pinnedRequests.value.has(idFn(r)));
  return [...pinned, ...incoming];
};

const httpId = (r) => `http_${r.timestamp}_${r.method}_${r.path}_${r.ip}`;
const dnsId = (r) => `dns_${r.timestamp}_${r.qname}_${r.qtype}_${r.ip}`;
const smtpId = (r) => `smtp_${r.timestamp}_${r.from}_${r.to}_${r.ip}`;

const fetchLiveRequests = async () => {
  if (liveFetchInFlight.value || document.hidden) {
    return;
  }
  liveFetchInFlight.value = true;
  liveAbort = new AbortController();
  const { signal } = liveAbort;

  try {
    if (!domain) {
      showError({ title: 'Domain not found' });
      return;
    }

    if (isLivePaused.value) {
      const count = await countNewRequests(signal);
      if (!signal.aborted) {
        newRequestsCount.value = count;
      }
      return;
    }

    const jobs = [];
    if (showHttp.value) {
      jobs.push(
        apiPost('/api/getRequests', buildLiveBody('http'), signal).then(async (response) => ({
          type: 'http',
          response,
        }))
      );
    }
    if (showDns.value) {
      jobs.push(
        apiPost('/api/getDNSRequests', buildLiveBody('dns'), signal).then(async (response) => ({
          type: 'dns',
          response,
        }))
      );
    }
    if (showSmtp.value) {
      jobs.push(
        apiPost('/api/getSMTPRequests', buildLiveBody('smtp'), signal).then(async (response) => ({
          type: 'smtp',
          response,
        }))
      );
    }

    if (jobs.length === 0) {
      return;
    }

    const settled = await Promise.all(jobs);
    if (settled.some(({ response }) => !response.ok)) {
      showError({ title: 'Fetch error' });
      return;
    }

    const timestamps = [];
    for (const { type, response } of settled) {
      const result = await response.json();
      const incoming = result.requests || [];
      incoming.forEach((r) => {
        if (typeof r.timestamp === 'number') {
          timestamps.push(r.timestamp);
        }
      });
      const replace = lastUpdate.value === null || !typePrimed[type];
      if (type === 'http') {
        const mapped = incoming.map(processHttpRequest);
        requests.value = replace ? mergePinned(requests.value, mapped, httpId) : [...requests.value, ...mapped];
        typePrimed.http = true;
      } else if (type === 'dns') {
        const mapped = incoming.map(processDnsRequest);
        dnsRequests.value = replace ? mergePinned(dnsRequests.value, mapped, dnsId) : [...dnsRequests.value, ...mapped];
        typePrimed.dns = true;
      } else if (type === 'smtp') {
        const mapped = incoming.map(processSmtpRequest);
        smtpRequests.value = replace ? mergePinned(smtpRequests.value, mapped, smtpId) : [...smtpRequests.value, ...mapped];
        typePrimed.smtp = true;
      }
    }

    trimRequestsToLimit();

    if (timestamps.length > 0) {
      const maxTs = Math.max(...timestamps);
      lastUpdate.value = lastUpdate.value === null ? maxTs : Math.max(lastUpdate.value, maxTs);
    }
  } catch (error) {
    if (error?.name === 'AbortError') {
      return;
    }
    showError({ title: 'Fetch error' });
  } finally {
    liveFetchInFlight.value = false;
  }
};

const trimRequestsToLimit = () => {
  const allRequests = sortedRequests.value;
  if (allRequests.length <= liveFeedLimit.value) {
    return;
  }

  const pinnedIds = pinnedRequests.value;
  const selectedId = selectedRequestId.value;
  
  const pinned = allRequests.filter(r => pinnedIds.has(r.id));
  const unpinned = allRequests.filter(r => !pinnedIds.has(r.id) && r.id !== selectedId);
  
  const keepCount = liveFeedLimit.value - pinned.length;
  const toKeep = [
    ...pinned,
    ...unpinned.slice(0, Math.max(0, keepCount))
  ];
  
  if (selectedId && !toKeep.some(r => r.id === selectedId)) {
    const selected = allRequests.find(r => r.id === selectedId);
    if (selected) {
      toKeep.push(selected);
    }
  }
  
  const keepIds = new Set(toKeep.map(r => r.id));
  
  requests.value = requests.value.filter(r => {
    const id = `http_${r.timestamp}_${r.method}_${r.path}_${r.ip}`;
    return keepIds.has(id);
  });
  
  dnsRequests.value = dnsRequests.value.filter(r => {
    const id = `dns_${r.timestamp}_${r.qname}_${r.qtype}_${r.ip}`;
    return keepIds.has(id);
  });
  
  smtpRequests.value = smtpRequests.value.filter(r => {
    const id = `smtp_${r.timestamp}_${r.from}_${r.to}_${r.ip}`;
    return keepIds.has(id);
  });
};

const countNewRequests = async (signal) => {
  try {
    if (!domain || !lastUpdate.value) return 0;

    const requestBody = {
      accessKey: domain.accessKey,
      after: lastUpdate.value,
      limit: liveFeedLimit.value,
      countOnly: true,
    };

    const jobs = [];
    if (showHttp.value) {
      const body = { ...requestBody };
      if (selectedPatternId.value !== null) {
        body.patternId = selectedPatternId.value;
      }
      jobs.push(apiPost('/api/getRequests', body, signal));
    }
    if (showDns.value) {
      jobs.push(apiPost('/api/getDNSRequests', requestBody, signal));
    }
    if (showSmtp.value) {
      jobs.push(apiPost('/api/getSMTPRequests', requestBody, signal));
    }
    if (jobs.length === 0) {
      return 0;
    }

    const responses = await Promise.all(jobs);
    if (responses.some((response) => !response.ok)) {
      return 0;
    }

    const results = await Promise.all(responses.map((response) => response.json()));
    return results.reduce((sum, result) => sum + (result.requests?.length || 0), 0);
  } catch (error) {
    if (error?.name === 'AbortError') {
      return 0;
    }
    return 0;
  }
};

const fetchArchiveRequests = async () => {
  archiveLoading.value = true;
  
  try {
    if (!domain) {
      showError({ title: 'Domain not found' });
      return;
    }
    
    const requestBody = {
      accessKey: domain.accessKey,
      limit: archivePageSize.value,
      offset: (archivePage.value - 1) * archivePageSize.value,
      sort: 'desc',
      before: Math.floor(Date.now() / 1000),
    };

    if (archiveSearchQuery.value) {
      requestBody.search = archiveSearchQuery.value;
    }

    const jobs = [];
    if (showHttp.value) {
      jobs.push(
        apiPost('/api/getRequests', requestBody).then(async (response) => ({ type: 'http', response }))
      );
    } else {
      requests.value = [];
    }
    if (showDns.value) {
      jobs.push(
        apiPost('/api/getDNSRequests', requestBody).then(async (response) => ({ type: 'dns', response }))
      );
    } else {
      dnsRequests.value = [];
    }
    if (showSmtp.value) {
      jobs.push(
        apiPost('/api/getSMTPRequests', requestBody).then(async (response) => ({ type: 'smtp', response }))
      );
    } else {
      smtpRequests.value = [];
    }

    const settled = await Promise.all(jobs);
    if (settled.some(({ response }) => !response.ok)) {
      showError({ title: 'Fetch error' });
      return;
    }

    let hasMore = false;
    for (const { type, response } of settled) {
      const result = await response.json();
      hasMore = hasMore || !!result.hasMore;
      if (type === 'http') {
        requests.value = (result.requests || []).map(processHttpRequest);
      } else if (type === 'dns') {
        dnsRequests.value = (result.requests || []).map(processDnsRequest);
      } else if (type === 'smtp') {
        smtpRequests.value = (result.requests || []).map(processSmtpRequest);
      }
    }
    archiveHasMore.value = hasMore;
  } catch (error) {
    showError({ title: 'Fetch error' });
  } finally {
    archiveLoading.value = false;
  }
};

let searchTimeout = null;
const performArchiveSearch = () => {
  if (searchTimeout) {
    clearTimeout(searchTimeout);
  }
  searchTimeout = setTimeout(() => {
    archivePage.value = 1;
    fetchArchiveRequests();
  }, 500);
};

const switchToLiveMode = () => {
  viewMode.value = 'live';
  isLivePaused.value = false;
  newRequestsCount.value = 0;
  
  archiveSearchQuery.value = '';
  archivePage.value = 1;
  
  lastUpdate.value = null;
  resetTypePrimed();
  
  pinnedRequestsData.value.forEach((pinnedRequest) => {
    const existsInArrays = sortedRequests.value.some(r => r.id === pinnedRequest.id);
    if (!existsInArrays) {
      if (!pinnedRequest.addedFromArchive) {
        pinnedRequest.addedFromArchive = true;
      }
      ensurePinnedRequestInArrays(pinnedRequest);
    }
  });
  
  fetchLiveRequests();
  startLiveInterval();
};

const switchToArchiveMode = () => {
  viewMode.value = 'archive';
  stopLiveInterval();
  if (liveAbort) {
    liveAbort.abort();
  }
  fetchArchiveRequests();
};


const toggleLivePause = () => {
  isLivePaused.value = !isLivePaused.value;
  if (isLivePaused.value) {
    stopLiveInterval();
  } else {
    newRequestsCount.value = 0;
    startLiveInterval();
    fetchLiveRequests();
  }
};


const prevPage = () => {
  if (archivePage.value > 1) {
    archivePage.value--;
    archivePageInput.value = archivePage.value;
    fetchArchiveRequests();
  }
};

const nextPage = () => {
  if (archiveHasMore.value) {
    archivePage.value++;
    archivePageInput.value = archivePage.value;
    fetchArchiveRequests();
  }
};

const goToPage = () => {
  const page = parseInt(archivePageInput.value);
  if (isNaN(page) || page < 1) {
    archivePageInput.value = archivePage.value;
    return;
  }
  if (page !== archivePage.value) {
    archivePage.value = page;
    fetchArchiveRequests();
  }
};

watch(archivePage, (newPage) => {
  archivePageInput.value = newPage;
});

// Interval management
const startLiveInterval = () => {
  if (intervalId.value) {
    clearInterval(intervalId.value);
  }
  intervalId.value = setInterval(fetchLiveRequests, 5000);
};

const stopLiveInterval = () => {
  if (intervalId.value) {
    clearInterval(intervalId.value);
    intervalId.value = null;
  }
};

const filterByPattern = () => {
  if (viewMode.value === 'live') {
    requests.value = [];
    dnsRequests.value = [];
    smtpRequests.value = [];
    lastUpdate.value = null;
    resetTypePrimed();
    fetchLiveRequests();
  }
};

const onVisibilityChange = () => {
  if (viewMode.value !== 'live' || isLivePaused.value) {
    return;
  }
  if (document.hidden) {
    stopLiveInterval();
  } else {
    fetchLiveRequests();
    startLiveInterval();
  }
};

onMounted(() => {
  loadPinnedRequests();
  document.addEventListener('visibilitychange', onVisibilityChange);
  
  fetchPatterns();
  if (viewMode.value === 'live') {
    pinnedRequestsData.value.forEach((pinnedRequest) => {
      ensurePinnedRequestInArrays(pinnedRequest);
    });
    fetchLiveRequests();
    startLiveInterval();
  } else {
    fetchArchiveRequests();
  }
});

watch(() => router.currentRoute.value.params.id, (newId, oldId) => {
  if (newId !== oldId) {
    loadPinnedRequests();
  }
});

onUnmounted(() => {
  stopLiveInterval();
  if (liveAbort) {
    liveAbort.abort();
  }
  document.removeEventListener('visibilitychange', onVisibilityChange);
});

const patchRequestField = (request, field, value) => {
  request[field] = value;
  if (selectedRequest.value && selectedRequest.value.id === request.id) {
    selectedRequest.value = { ...selectedRequest.value, [field]: value };
  }
  if (request.type === 'http') {
    const index = requests.value.findIndex((r) => httpId(r) === request.id);
    if (index !== -1) {
      requests.value[index] = { ...requests.value[index], [field]: value };
    }
  } else if (request.type === 'smtp') {
    const index = smtpRequests.value.findIndex((r) => smtpId(r) === request.id);
    if (index !== -1) {
      smtpRequests.value[index] = { ...smtpRequests.value[index], [field]: value };
    }
  }
};

const loadRequestDetail = async (request) => {
  if (!domain || !request.mongoId) {
    return;
  }
  try {
    const response = await apiPost('/api/getRequestDetail', {
      accessKey: domain.accessKey,
      id: request.mongoId,
      type: request.type,
    });
    if (!response.ok) {
      return;
    }
    const data = await response.json();
    if (request.type === 'http' && data.rawrequest) {
      patchRequestField(request, 'raw', atou(data.rawrequest));
    } else if (request.type === 'smtp' && data.data) {
      patchRequestField(request, 'data', atou(data.data));
    }
  } catch (error) {
    showError({ title: 'Fetch error' });
  }
};

const selectRequest = async (request) => {
  selectedRequest.value = request;
  selectedRequestId.value = request.id;
  if ((request.type === 'http' && !request.raw) || (request.type === 'smtp' && !request.data)) {
    await loadRequestDetail(request);
  }
};

const togglePin = (request) => {
  if (pinnedRequests.value.has(request.id)) {
    const pinnedData = pinnedRequestsData.value.get(request.id);
    pinnedRequests.value.delete(request.id);
    pinnedRequestsData.value.delete(request.id);
    
    if (viewMode.value === 'live' && pinnedData && pinnedData.addedFromArchive) {
      let existsInRawArrays = false;
      if (request.type === 'http') {
        existsInRawArrays = requests.value.some(r => {
          const id = `http_${r.timestamp}_${r.method}_${r.path}_${r.ip}`;
          return id === request.id;
        });
      } else if (request.type === 'dns') {
        existsInRawArrays = dnsRequests.value.some(r => {
          const id = `dns_${r.timestamp}_${r.qname}_${r.qtype}_${r.ip}`;
          return id === request.id;
        });
      } else if (request.type === 'smtp') {
        existsInRawArrays = smtpRequests.value.some(r => {
          const id = `smtp_${r.timestamp}_${r.from}_${r.to}_${r.ip}`;
          return id === request.id;
        });
      }
      
      if (!existsInRawArrays) {
        return;
      }
      
      let count = 0;
      if (request.type === 'http') {
        count = requests.value.filter(r => {
          const id = `http_${r.timestamp}_${r.method}_${r.path}_${r.ip}`;
          return id === request.id;
        }).length;
      } else if (request.type === 'dns') {
        count = dnsRequests.value.filter(r => {
          const id = `dns_${r.timestamp}_${r.qname}_${r.qtype}_${r.ip}`;
          return id === request.id;
        }).length;
      } else if (request.type === 'smtp') {
        count = smtpRequests.value.filter(r => {
          const id = `smtp_${r.timestamp}_${r.from}_${r.to}_${r.ip}`;
          return id === request.id;
        }).length;
      }
      
      if (count === 1) {
        removePinnedRequestFromArrays(request);
      }
    }
    
    savePinnedRequests();
  } else {
    const existsInArrays = sortedRequests.value.some(r => r.id === request.id);
    const addedFromArchive = !existsInArrays && viewMode.value === 'archive';
    
    pinnedRequests.value.add(request.id);
    pinnedRequestsData.value.set(request.id, { 
      ...request, 
      addedFromArchive: addedFromArchive 
    });
    
    if (viewMode.value === 'live') {
      ensurePinnedRequestInArrays(request);
    }
    
    savePinnedRequests();
  }
};

const removePinnedRequestFromArrays = (request) => {
  const matchesPinnedRequest = (r, pinnedReq) => {
    if (pinnedReq.type === 'http') {
      return r.timestamp === pinnedReq.timestamp &&
             r.method === pinnedReq.method &&
             r.path === pinnedReq.path &&
             r.ip === pinnedReq.ip;
    } else if (pinnedReq.type === 'dns') {
      return r.timestamp === pinnedReq.timestamp &&
             r.qname === pinnedReq.qname &&
             r.qtype === pinnedReq.qtype &&
             r.ip === pinnedReq.ip;
    } else if (pinnedReq.type === 'smtp') {
      return r.timestamp === pinnedReq.timestamp &&
             r.from === pinnedReq.from &&
             r.to === pinnedReq.to &&
             r.ip === pinnedReq.ip;
    }
    return false;
  };
  
  if (request.type === 'http') {
    const index = requests.value.findIndex(r => matchesPinnedRequest(r, request));
    if (index !== -1) {
      requests.value.splice(index, 1);
    }
  } else if (request.type === 'dns') {
    const index = dnsRequests.value.findIndex(r => matchesPinnedRequest(r, request));
    if (index !== -1) {
      dnsRequests.value.splice(index, 1);
    }
  } else if (request.type === 'smtp') {
    const index = smtpRequests.value.findIndex(r => matchesPinnedRequest(r, request));
    if (index !== -1) {
      smtpRequests.value.splice(index, 1);
    }
  }
};

const ensurePinnedRequestInArrays = (request) => {
  const exists = sortedRequests.value.some(r => r.id === request.id);
  if (exists) {
    return;
  }
  
  const pinnedData = pinnedRequestsData.value.get(request.id);
  if (pinnedData) {
    pinnedData.addedFromArchive = true;
  }
  
  if (request.type === 'http') {
    const httpRequest = {
      mongoId: request.mongoId,
      method: request.method,
      path: request.path,
      raw: request.raw,
      datetime: request.datetime,
      ip: request.ip,
      timestamp: request.timestamp
    };
    requests.value = [httpRequest, ...requests.value];
  } else if (request.type === 'dns') {
    const dnsRequest = {
      mongoId: request.mongoId,
      qname: request.qname,
      qtype: request.qtype,
      datetime: request.datetime,
      ip: request.ip,
      timestamp: request.timestamp
    };
    dnsRequests.value = [dnsRequest, ...dnsRequests.value];
  } else if (request.type === 'smtp') {
    const smtpRequest = {
      mongoId: request.mongoId,
      from: request.from,
      to: request.to,
      data: request.data,
      datetime: request.datetime,
      ip: request.ip,
      timestamp: request.timestamp
    };
    smtpRequests.value = [smtpRequest, ...smtpRequests.value];
  }
};

watch([requests, dnsRequests, smtpRequests], () => {
  if (selectedRequestId.value && viewMode.value === 'live') {
    const allRequests = sortedRequests.value;
    const stillExists = allRequests.some(r => r.id === selectedRequestId.value);
    if (!stillExists) {
      selectedRequest.value = null;
      selectedRequestId.value = null;
    }
  }
}, { deep: true });

const copyAccessKey = async () => {
  try {
    if (domain) {
      await navigator.clipboard.writeText(domain.accessKey);
      showSuccess({
        title: 'Access Key copied',
        message: 'Access Key copied to clipboard.'
      });
    } else {
      showError({
        title: 'Domain not found'
      });
    }
  } catch (error) {
    showError({
      title: 'Access Key copy error'
    });
  }
};

const copyDomain = async () => {
  try {
    if (domain) {
      await navigator.clipboard.writeText(domain.name);
      showSuccess({
        title: 'Domain copied',
        message: 'Domain copied to clipboard.'
      });
    } else {
      showError({
        title: 'Domain not found'
      });
    }
  } catch (error) {
    showError({
      title: 'Domain copy error'
    });
  }
};

const downloadRawMessage = () => {
  const blob = new Blob([selectedRequest.value.data], { type: 'text/plain' });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = 'message.eml';
  a.click();
  URL.revokeObjectURL(url);
};

const copyMessageContent = async () => {
  try {
    if (selectedRequest.value && selectedRequest.value.data) {
      await navigator.clipboard.writeText(selectedRequest.value.data);
      showMessageCopyTooltip.value = true;
      setTimeout(() => {
        showMessageCopyTooltip.value = false;
      }, 2000);
      showSuccess({
        title: 'Message content copied',
        message: 'Message content copied to clipboard.'
      });
    } else {
      showError({
        title: 'No message content',
        message: 'No message content to copy.'
      });
    }
  } catch (error) {
    showError({
      title: 'Copy error',
      message: 'Failed to copy message content to clipboard.'
    });
  }
};

const editPaths = () => {
  router.push(`/paths/${router.currentRoute.value.params.id}`);
};

const toggleHttp = () => {
  showHttp.value = !showHttp.value;
  if (showHttp.value && viewMode.value === 'live' && !isLivePaused.value) {
    typePrimed.http = false;
    fetchLiveRequests();
  } else if (viewMode.value === 'archive') {
    fetchArchiveRequests();
  }
};

const toggleDns = () => {
  showDns.value = !showDns.value;
  if (showDns.value && viewMode.value === 'live' && !isLivePaused.value) {
    typePrimed.dns = false;
    fetchLiveRequests();
  } else if (viewMode.value === 'archive') {
    fetchArchiveRequests();
  }
};

const toggleSmtp = () => {
  showSmtp.value = !showSmtp.value;
  if (showSmtp.value && viewMode.value === 'live' && !isLivePaused.value) {
    typePrimed.smtp = false;
    fetchLiveRequests();
  } else if (viewMode.value === 'archive') {
    fetchArchiveRequests();
  }
};

const editDnsRecords = () => {
  router.push(`/dns/${router.currentRoute.value.params.id}`);
};
</script>

<style scoped>
button {
  position: relative;
  margin-right: 10px;
}

button:last-of-type {
  margin-right: 0;
}

.icon-btn {
  background: transparent;
  border: none;
  color: #e0e0e0;
  cursor: pointer;
  padding: 4px 8px;
  margin-left: 8px;
  border-radius: 4px;
  transition: background 0.2s;
}

.icon-btn:hover {
  background: rgba(255, 255, 255, 0.1);
}

.main-toolbar {
  display: flex;
  align-items: center;
  gap: 12px;
  margin: 15px 0;
  padding: 10px;
  background: #1e1e1e;
  border: 1px solid #333;
  border-radius: 6px;
  flex-wrap: wrap;
}

.toolbar-group {
  display: flex;
  align-items: center;
  gap: 8px;
}

.toolbar-separator {
  width: 1px;
  height: 24px;
  background: #444;
  margin: 0 4px;
}

.toolbar-btn {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 6px 12px;
  background: #2a2a2a;
  border: 1px solid #444;
  color: #e0e0e0;
  cursor: pointer;
  border-radius: 4px;
  transition: all 0.2s;
  font-size: 14px;
}

.toolbar-btn:hover {
  background: #333;
  border-color: #555;
}

.toolbar-btn .material-icons {
  font-size: 18px;
}

.toolbar-btn .btn-text {
  white-space: nowrap;
}

@media (max-width: 768px) {
  .toolbar-btn .btn-text {
    display: none;
  }
  
  .toolbar-btn {
    padding: 6px;
  }
}

.toggle-btn {
  padding: 6px 12px;
  background: #2a2a2a;
  border: 1px solid #444;
  color: #e0e0e0;
  cursor: pointer;
  border-radius: 4px;
  transition: all 0.2s;
  font-size: 14px;
}

.toggle-btn:hover {
  background: #333;
  border-color: #555;
}

.toggle-btn.active {
  background: #444;
  color: #fff;
  border-color: #666;
}

.mode-btn {
  padding: 8px 16px;
  border: 1px solid #444;
  background: #1e1e1e;
  color: #e0e0e0;
  cursor: pointer;
  border-radius: 4px;
  position: relative;
  transition: all 0.2s ease-in-out;
}

.mode-btn:hover {
  background: #333;
  border-color: #555;
}

.mode-btn.active {
  background: #333;
  color: #fff;
  border-color: #555;
  box-shadow: 0 0 0 1px #666;
}

.mode-btn .badge {
  position: absolute;
  top: -8px;
  right: -8px;
  background: #dc3545;
  color: white;
  border-radius: 50%;
  width: 20px;
  height: 20px;
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 12px;
  font-weight: bold;
}

.live-controls {
  display: flex;
  gap: 10px;
  align-items: center;
  margin: 10px 0;
}

.live-controls .info {
  color: #666;
  font-size: 14px;
}

.live-btn {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 6px 12px;
  background: #2a2a2a;
  border: 1px solid #444;
  color: #e0e0e0;
  cursor: pointer;
  border-radius: 4px;
  transition: all 0.2s;
  font-size: 14px;
}

.live-btn:hover {
  background: #333;
  border-color: #555;
}

.live-btn.active {
  background: #444;
  color: #fff;
  border-color: #666;
}

.live-btn.active .material-icons {
  color: #ff4444;
}

.live-btn .material-icons {
  font-size: 18px;
  transition: color 0.2s;
}

.live-btn .btn-text {
  white-space: nowrap;
}

.archive-controls {
  margin: 10px 0;
}

.search-section {
  margin-bottom: 10px;
}

.search-input {
  width: 300px;
  padding: 8px;
  background: #1e1e1e;
  border: 1px solid #444;
  color: #e0e0e0;
  border-radius: 4px;
  font-size: 14px;
}

.search-input:focus {
  outline: none;
  border-color: #555;
  background: #2a2a2a;
}

.search-input::placeholder {
  color: #666;
}

.pagination-section {
  display: flex;
  gap: 10px;
  align-items: center;
}

.pagination-section button:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

.page-input {
  width: 60px;
  padding: 4px 8px;
  background: #1e1e1e;
  border: 1px solid #444;
  color: #e0e0e0;
  border-radius: 4px;
  text-align: center;
  font-size: 14px;
}

.page-input:focus {
  outline: none;
  border-color: #555;
  background: #2a2a2a;
}

.page-input:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

.total-info {
  color: #666;
  font-size: 14px;
}

.loading {
  padding: 20px;
  text-align: center;
  color: #666;
}

.request-list li.pinned {
  background-color: #2a2a1e;
  border-left: 3px solid #ffc107;
}

.request-list li.selected {
  background-color: #1e2a3a;
  border-left: 3px solid #007bff;
}

.request-list li.pinned.selected {
  background-color: #2a2f3a;
  border-left: 3px solid #ffc107;
}

.pin-btn {
  background: transparent;
  border: none;
  cursor: pointer;
  padding: 4px;
  display: flex;
  align-items: center;
  justify-content: center;
  width: 32px;
  height: 32px;
  border-radius: 4px;
  transition: background 0.2s;
  color: #e0e0e0;
}

.pin-btn:hover {
  background: rgba(255, 255, 255, 0.1);
}

.pin-btn .material-icons {
  font-size: 20px;
  color: #666;
  transition: all 0.2s;
}

.pin-btn:hover .material-icons {
  color: #999;
}

.pin-btn.pinned .material-icons {
  color: #ffc107;
}

.pin-btn.pinned:hover .material-icons {
  color: #ffd54f;
}

.pin-spacer {
  width: 32px;
}
</style>