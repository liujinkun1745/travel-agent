// Configuration is fixed at startup. No browser access to the service Key or the signing secret.
export const amap = typeof __TRAVEL_AMAP__ === 'undefined' ? {enabled: false, jsKey: ''} : __TRAVEL_AMAP__

let loading
export function loadMap(jsKey) {
  if (!loading) {
    window._AMapSecurityConfig = { serviceHost: location.origin + '/_AMapService' }
    loading = new Promise((resolve, reject) => {
      const script = document.createElement('script')
      const timer = setTimeout(() => fail(), 12000)
      function fail() {
        clearTimeout(timer)
        delete window.travelAmapReady
        script.remove()
        reject(new Error('地图未能加载'))
      }
      script.onerror = fail
      window.travelAmapReady = () => {
        clearTimeout(timer)
        delete window.travelAmapReady
        if (window.AMap?.Map) resolve(window.AMap)
        else fail()
      }
      script.src = 'https://webapi.amap.com/maps?v=2.0&key=' + encodeURIComponent(jsKey) + '&callback=travelAmapReady'
      document.head.appendChild(script)
    }).catch(error => { loading = undefined; throw error })
  }
  return loading
}
