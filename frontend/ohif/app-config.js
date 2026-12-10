/**
 * OHIF Viewer v3 configuration for Tiragn (FR-VIEW-01). Served at /ohif/app-config.js.
 *
 * OHIF runs in an iframe on the same origin as the Tiragn app, which sets
 * window.TIRAGN_OHIF = { dicomweb, token } before loading it:
 *   - dicomweb: the DICOMweb proxy (the only image endpoint the browser may call, FR-SEC-02);
 *   - token: the current sign-in JWT, renewed by the app before it expires (15 minutes); empty on
 *     the public judge tour, where the proxy serves only the tour case's studies.
 * Every request to the proxy carries the current token, read at send time, so a long reading
 * session keeps working after the token is renewed. OHIF is never given AWS or Orthanc
 * credentials, and opened outside the app it has no data source.
 */
;(function () {
  var host = null
  try { host = window.parent !== window ? window.parent.TIRAGN_OHIF : null } catch { host = null }
  var proxy = host && host.dicomweb ? String(host.dicomweb).replace(/\/+$/, '') + '/dicomweb' : ''
  var token = function () { try { return window.parent.TIRAGN_OHIF.token || '' } catch { return "" } }
  var isProxy = function (url) { return !!proxy && typeof url === 'string' && url.indexOf(proxy) === 0 }

  // XMLHttpRequest (dicomweb-client and the image loader): add or replace Authorization.
  var open = XMLHttpRequest.prototype.open
  var setHeader = XMLHttpRequest.prototype.setRequestHeader
  var send = XMLHttpRequest.prototype.send
  XMLHttpRequest.prototype.open = function (method, url) {
    this.__tiragn = isProxy(String(url))
    this.__tiragnAuth = false
    return open.apply(this, arguments)
  }
  XMLHttpRequest.prototype.setRequestHeader = function (name, _value) {
    if (this.__tiragn && String(name).toLowerCase() === 'authorization') {
      this.__tiragnAuth = true
      return token() ? setHeader.call(this, name, 'Bearer ' + token()) : undefined
    }
    return setHeader.apply(this, arguments)
  }
  XMLHttpRequest.prototype.send = function () {
    if (this.__tiragn && !this.__tiragnAuth && token()) setHeader.call(this, 'Authorization', 'Bearer ' + token())
    return send.apply(this, arguments)
  }
  // fetch (thumbnails, some loaders)
  var nativeFetch = window.fetch.bind(window)
  window.fetch = function (input, init) {
    var url = typeof input === 'string' ? input : input && input.url
    if (!isProxy(url)) return nativeFetch(input, init)
    var headers = new Headers((init && init.headers) || (typeof input !== 'string' && input.headers) || undefined)
    if (token()) headers.set('Authorization', 'Bearer ' + token())
    else headers.delete('Authorization')
    return nativeFetch(input, Object.assign({}, init || {}, { headers: headers }))
  }

  window.config = {
    name: 'tiragn',
    routerBasename: '/ohif',
    extensions: [],
    modes: [],
    // No first-run walkthrough over the images: our radiologists and visitors to the public tour
    // open the viewer to read a study, not to take OHIF's guided tour.
    customizationService: { 'ohif.tours': { $set: [] } },
    showStudyList: false,
    // OHIF's banner about its own regulatory status covered the bottom of the image. Our Terms
    // of Service cover how the platform may be used, so the banner is not shown.
    investigationalUseDialog: { option: 'never' },
    maxNumberOfWebWorkers: 3,
    showWarningMessageForCrossOrigin: false,
    showCPUFallbackMessage: true,
    showLoadingIndicator: true,
    strictZSpacingForVolumeViewport: true,
    // Gentle on slow links (NFR-03/04): fewer parallel prefetches than the default 25.
    maxNumRequests: { interaction: 100, thumbnail: 5, prefetch: 10 },
    showErrorDetails: 'production',
    defaultDataSourceName: 'tiragn',
    dataSources: proxy ? [
      {
        namespace: '@ohif/extension-default.dataSourcesModule.dicomweb',
        sourceName: 'tiragn',
        configuration: {
          friendlyName: 'Tiragn',
          name: 'tiragn',
          wadoUriRoot: proxy,
          qidoRoot: proxy,
          wadoRoot: proxy,
          qidoSupportsIncludeField: true,
          imageRendering: 'wadors',
          thumbnailRendering: 'wadors',
          enableStudyLazyLoad: true,
          supportsFuzzyMatching: false,
          supportsWildcard: false,
          staticWado: false,
          singlepart: 'bulkdata,video',
          omitQuotationForMultipartRequest: true,
          bulkDataURI: {
            enabled: true,
            relativeResolution: 'studies',
            // The image store writes its own address into BulkDataURI; send it through the proxy.
            transform: function (url) { return String(url).replace(/^.*?\/dicom-web\//, proxy + '/') },
          },
        },
      },
    ] : [],
  }
})()
