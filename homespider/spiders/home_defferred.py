import scrapy
from scrapy import Request
from ..items import HomespiderItem
from urllib import parse
import json
from scrapy.utils.defer import maybe_deferred_to_future
from twisted.internet.defer import DeferredList
import logging
import pymysql
import math

class HomeDefferredSpider(scrapy.Spider):
    name = "home_defferred"
    allowed_domains = ["realestate.co.nz", "platform.realestate.co.nz"]
    
    realestate_header = {"Accept": "application/json", "user-agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/154.0.0.0 Safari/537.36 Edg/154.0.0.0"}
     # nz_regions_size = 21
    nz_regions = ['auckland', 'canterbury', 'waikato', 'bay-of-plenty', 'northland', 'wellington', 'manawatu-whanganui', 'central-otago-lakes-district', 'otago', 'hawkes-bay', 'taranaki', 'coromandel', 'nelson-bays', 'southland', 'central-north-island', 'wairarapa', 'marlborough', 'west-coast', 'pacific-islands', 'gisborne', 'confidential']
    # nz_regions = ['pacific-islands', 'gisborne']
    house_categories = ['residential', 'commercial', 'rural', 'business']

    start_urls = ["https://www.realestate.co.nz/residential/sale?by=latest"]
    root_url = "https://www.realestate.co.nz"
    media_url = "https://mediaserver.realestate.co.nz"

    #example: https://platform.realestate.co.nz/search/v1/listings/42501188?include=agents,offices
    attributes_base_url = "https://platform.realestate.co.nz/search/v1/listings/"
    attributes_url_params = "agents,offices"

    #example: https://platform.realestate.co.nz/search/v1/schools?filter[geocode]=172.6241458173,-43.519763296246&filter[includeNearby]=true&page[responseType]=no-geo&page[limit]=30
    schools_base_url = "https://platform.realestate.co.nz/search/v1/schools?" 

    #example: https://platform.realestate.co.nz/search/v1/properties/z10wnbw6c
    properties_base_url = "https://platform.realestate.co.nz/search/v1/properties/"

    #example: https://platform.realestate.co.nz/search/v1/childcares?filter[ids][]=bbbbbbs0c&filter[ids][]=bbbbbbyxc&filter[ids][]=bbbbbbXyc&filter[ids][]=bbbbbb20c&filter[ids][]=bbbbbbryc&filter[ids][]=bbbbbbb0c&filter[ids][]=bbbbbbvxc&filter[ids][]=bbbbbbQvc&filter[ids][]=bbbbbbP4&filter[ids][]=bbbbbbKxc&filter[ids][]=bbbbbbHwc&filter[ids][]=bbbbbbm0c&filter[ids][]=bbbbbbl0c&filter[ids][]=bbbbbbBwc&filter[ids][]=bbbbbbPzc&filter[ids][]=bbbbbbP1c&filter[ids][]=bbbbbbKwc&filter[ids][]=bbbbbbBxc&filter[ids][]=bbbbbbg5&filter[ids][]=bbbbbb0wc&filter[ids][]=bbbbbb5wc&filter[ids][]=bbbbbbZwc&filter[ids][]=bbbbbbLyc&filter[ids][]=bbbbbbnxc&filter[ids][]=bbbbbbR4&filter[ids][]=bbbbbbr0c&filter[ids][]=bbbbbbz0c&filter[ids][]=bbbbbbFwc&filter[ids][]=bbbbbbf5&filter[ids][]=bbbbbbxxc&page[limit]=30
    childcares_base_url = "https://platform.realestate.co.nz/search/v1/childcares?"

    #example: https://platform.realestate.co.nz/search/v1/listings?filter[category][]=res_sale&filter[district][]=224&page[offset]=0&page[limit]=20&page[groupBy]=latest
    new_listings_url = "https://platform.realestate.co.nz/search/v1/listings?"

    latest_request_page = 1

    def __init__(self, cat=None, url=None, **kwargs):
        super().__init__(**kwargs)
        # self.spider_url = url
        # urls = url.split('/')
        # self.spider_category = urls[3]
        # if len(urls) >= 7:
        #     self.spider_region = urls[5]
        # elif len(urls) <= 5:
        #     self.spider_region = None
        # else:
        #     self.spider_region = urls[-1].split('?')[0]
        self.spider_cat = cat
        if cat == 'res_sale':
            self.spider_category = 'residential'
        elif cat =='rural_sale':
            self.spider_category = 'rural'
        elif cat =='com_sale':
            self.spider_category = 'commercial'
        else:
            self.spider_category = 'business'            
        
        logging.info(self.spider_category)

        self.conn = pymysql.connect(
            host='localhost',
            user='root',
            password='Xl1!Qb2@Hy3#Yy4$',
            database='homue_api',
            port=3366
        )       
        
        district_sql = "SELECT third_party_city.origin_id, third_party_region.slug FROM third_party_city JOIN third_party_region ON parent_id = third_party_region.origin_id WHERE third_party_city.origin_id=220"
        cursor = self.conn.cursor()
        cursor.execute(district_sql)
        district_results = cursor.fetchall()
        self.third_party_district_ids = [{'id': item[0], 'region': item[1]} for item in district_results]
        self.page_limit = 20
        
        new_listings_seq_params = {
            'filter[category][]': f'{cat}',
            'filter[district][]': self.third_party_district_ids[0].get('id'),
            'page[offset]': 0,
            'page[limit]': self.page_limit,
            'page[groupBy]': 'latest'
        }
        self.new_start_req_url = self.new_listings_url + parse.urlencode(new_listings_seq_params)
                        
        cursor.close()
        self.conn.close()

        # self.max_unsold_house_id = ''
        self.has_smaller_house_id = False
        self.current_seq_district_id = 0
        
        # logging.info(f'max_unsold_house_id: {self.max_unsold_house_id}')
        logging.info(f'district_ids: {self.third_party_district_ids}')
        logging.info(f'new_start_req_url: {self.new_start_req_url}')
        

    def start_requests(self):
        # logging.info(f'start_url: {self.spider_url}')
        yield Request(url=self.new_start_req_url, headers=self.realestate_header, callback=self.parse)

    def parse(self, response):
        # logging.info(f'response.text: {response.text}')
        if response.status == 200:
            json_data = json.loads(response.text)
            meta_data = json_data.get('meta')
            listings_data = json_data.get('data')
            logging.info(f'meta_data: {meta_data}')
            # logging.info(listings_data)
            
            for house in listings_data:
                house_item = self.parse_listings_infodata(house=house)
                property_short_id = house_item.get('propertyShortId')
                # logging.info(house_item)
                if property_short_id is not None:
                    property_url = self.properties_base_url + property_short_id
                    yield Request(
                        url=property_url,
                        headers=self.realestate_header,
                        callback=self.parse_property,
                        cb_kwargs={
                            'house_item': house_item
                        }
                    )
                else:
                    yield house_item
            
            totalResults = meta_data.get('totalResults')
            pageNumber = meta_data.get('pageNumber')
            totalPages = math.ceil(totalResults / self.page_limit) if self.page_limit else 0
            logging.info(f'totalResults: {totalResults}')
            logging.info(f'totalPages: {totalPages}')
            logging.info(f'pageNumber: {pageNumber}')
            logging.info(f'current_seq_district_id: {self.current_seq_district_id}')
            if self.current_seq_district_id >= len(self.third_party_district_ids):
                logging.info('All districts crawled.')
                return
            
            if pageNumber < totalPages:
                page_offset = self.page_limit * pageNumber
            else:
                self.current_seq_district_id += 1
                if self.current_seq_district_id >= len(self.third_party_district_ids):
                    logging.info('All districts crawled.')
                    return
                page_offset = 0
            
            district_id = self.third_party_district_ids[self.current_seq_district_id].get('id')  
            new_listings_seq_params = {
                'filter[category][]': f'{self.spider_cat}',
                'filter[district][]': district_id,
                'page[offset]': page_offset,
                'page[limit]': self.page_limit,
                'page[groupBy]': 'latest'
            }
            next_page_url = self.new_listings_url + parse.urlencode(new_listings_seq_params)
            logging.info(f'next_page_url: {next_page_url}')
            yield Request(url=next_page_url, headers=self.realestate_header, callback=self.parse)           
            
            # if self.current_seq_district_id <= len(self.third_party_district_ids) - 1:
            #     if pageNumber < totalPages:
            #         page_offset = self.page_limit * pageNumber
            #         new_listings_seq_params = {
            #             'filter[category][]': f'{self.spider_cat}',
            #             'filter[district][]': self.third_party_district_ids[self.current_seq_district_id].get('id'),
            #             'page[offset]': page_offset,
            #             'page[limit]': self.page_limit,
            #             'page[groupBy]': 'latest'
            #         }
            #         next_page_url = self.new_listings_url + parse.urlencode(new_listings_seq_params)
            #         logging.info(f'next_page_url: {next_page_url}')
            #         yield Request(url=next_page_url, headers=self.realestate_header, callback=self.parse)
            #     else:
            #         self.current_seq_district_id += 1
            #         if self.current_seq_district_id > len(self.third_party_district_ids) - 1:
            #             pass
            #         else:
            #             page_offset = 0
            #             new_listings_seq_params = {
            #                 'filter[category][]': f'{self.spider_cat}',
            #                 'filter[district][]': self.third_party_district_ids[self.current_seq_district_id].get('id'),
            #                 'page[offset]': page_offset,
            #                 'page[limit]': self.page_limit,
            #                 'page[groupBy]': 'latest'
            #             }
            #             next_page_url = self.new_listings_url + parse.urlencode(new_listings_seq_params)                
            #             logging.info(f'next_page_url: {next_page_url}')
            #             yield Request(url=next_page_url, headers=self.realestate_header, callback=self.parse)
            # else:
            #     pass
            
            #unused
            # logging.info(f'response.status: {response.status}')
            # for house in response.css('div.listing-tile'):
            #     detail_page_link = house.css("div.tile--body>div.relative:last-child>a::attr(href)").get()
            #     if detail_page_link is not None:
            #         house_id = detail_page_link.split("/")[1]
            #         if house_id <= self.max_unsold_house_id:
            #             self.has_smaller_house_id = True
            #         else:
            #             attributes_api_url = self.attributes_base_url + house_id + '?include=' + parse.quote(self.attributes_url_params)
            #             yield Request(attributes_api_url, headers=self.realestate_header, callback=self.parse_detail)
            # if self.has_smaller_house_id == True:
            #     pass
            # else:
            #     next_page = response.css('div.paginated-items>div.paginated-items__control:last-child a').get()
            #     if next_page is not None:
            #         self.latest_request_page = self.latest_request_page + 1
            #         next_page_url = f'{self.spider_url}&page={self.latest_request_page}'
            #         logging.info(next_page_url)
            #         yield Request(url=next_page_url, headers=self.realestate_header, callback=self.parse)
    
    def parse_listings_infodata(self, house):
        house_attributes = house.get('attributes')
        relationships = house.get('relationships')
        detail_address = house_attributes.get('address')
        full_address = detail_address.get('full-address')
        display_address = detail_address.get('display-address')
        house_item = HomespiderItem()
        house_item['url'] = house_attributes.get('website-full-url')
        house_item['houseId'] = house.get('id')
        house_item['category'] = self.spider_category
        house_item['propertyType'] = house_attributes.get('listing-sub-type')
        house_item['ownership'] = house_attributes.get('title-type')
        house_item['openHomeTimes'] = house_attributes.get('open-homes')
        
        house_item['regionName'] = detail_address.get('region')
        house_item['cityName'] = detail_address.get('district')
        house_item['districtName'] = detail_address.get('suburb')
        house_item['unitNumber'] = detail_address.get('unit-number')
        house_item['streetNumber'] = detail_address.get('street-number')
        house_item['streetName'] = detail_address.get('street')
        house_item['detail_address'] = detail_address
        house_item['slugRegion'] = detail_address.get('region-slug')
        house_item['region_fq_slug'] = detail_address.get('region-fq-slug')
        house_item['city_fq_slug'] = detail_address.get('district-fq-slug')
        house_item['district_fq_slug'] = detail_address.get('suburb-display-fq-slug')
        
        house_item['listing_type'] = house_attributes.get('listing-type')            
        house_item['title'] = display_address if len(display_address) != 0 else house_attributes.get('header')
        house_item['englishDescription'] = house_attributes.get('description')
        house_item['landArea'] = house_attributes.get('land-area')
        house_item['landAreaUnit'] = house_attributes.get('land-area-unit')
        house_item['floorArea'] = house_attributes.get('floor-area')
        house_item['floorAreaUnit'] = house_attributes.get('floor-area-unit')
        house_item['listing_no'] = house_attributes.get('listing-no')
        house_item['garageParking'] = house_attributes.get('parking-garage-count')
        house_item['offStreetParking'] = house_attributes.get('parking-covered-count') 
        house_item['hasSwimmingPool'] = house_attributes.get('has-swimming-pool')
        house_item['priceDisplay'] = house_attributes.get('price-display')
        house_item['priceCode'] = house_attributes.get('price-code')
        house_item['auctionTime'] = house_attributes.get('auction-time')
        house_item['auctionAddress'] = house_attributes.get('auction-location')
        house_item['tenderTime'] = house_attributes.get('tender-date')
        house_item['deadlineTime'] = house_attributes.get('deadline-date')
        house_item['otherFacilities'] = house_attributes.get('other-features')  
        house_item['videoSrc'] = house_attributes.get('videos')
        house_item['latitude'] = detail_address.get('latitude')
        house_item['longtitude'] = detail_address.get('longitude')
        house_item['address'] = full_address
        house_item['subtitle'] = house_attributes.get('header')
        house_item['pubished_date'] = house_attributes.get('published-date')
        propertyShortId = house_attributes.get('property-short-id')
        house_item['propertyShortId'] = propertyShortId            
        
        photos = []
        for photo_item in house_attributes['photos']:
            photo_url = self.media_url + photo_item['base-url'] + '.jpg'
            photo = {"original_name": "", "url": photo_url}
            photos.append(photo)
        house_item['photos'] = photos
        
        house_item['primarySchool'] = house_attributes.get('schools')
        house_item['childCares'] = house_attributes.get('child-cares')
        
        house_item['agency'] = relationships.get('offices')
        house_item['agents'] = relationships.get('agents')            
        
        # if propertyShortId is not None:
        #     property_url = self.properties_base_url + propertyShortId
        #     property_request = Request(url=property_url, headers=self.realestate_header)
        #     property_deferred = self.crawler.engine.download(property_request)
        #     property_response = await maybe_deferred_to_future(property_deferred)
        #     property_json_data = json.loads(property_response.text)
        #     properties_data = property_json_data['data']
        #     if properties_data is not None:
        #         council_information = properties_data.get('attributes').get('council-information')
        #         if council_information is not None:
        #             house_item['capitalValue'] = properties_data.get('attributes').get('council-information').get('capital-value')
                
        #         house_item['buildingAge'] = properties_data.get('building-age')
        # logging.info(house_item)
        # yield house_item
        return house_item

                        
    def parse_property(self, response, house_item):
        if response.status == 200:
            property_json_data = json.loads(response.text)
            properties_data = property_json_data.get('data')
            if properties_data:
                attributes = properties_data.get('attributes') or {}
                council_information = attributes.get('council-information')
                if council_information:
                    house_item['capitalValue'] = council_information.get('capital-value')
                house_item['buildingAge'] = properties_data.get('building-age')
        yield house_item  
    
    #unused
    async def parse_detail(self, data):
        # json_data = json.loads(response.text)
        # data = json_data.get('data')
        house_attributes = data.get('attributes')
        detail_address = house_attributes.get('address')
        # included_data = json_data.get('included')
        full_address = detail_address.get('full-address')
        relationships = data.get('relationships')
        
        house_item = HomespiderItem()
        house_item['url'] = house_attributes.get('website-full-url')
        house_item['houseId'] = data.get('id')
        house_item['category'] = self.spider_category
        house_item['propertyType'] = house_attributes.get('listing-sub-type')
        house_item['ownership'] = house_attributes.get('title-type')
        house_item['openHomeTimes'] = house_attributes.get('open-homes')
        house_item['regionName'] = detail_address.get('region')
        house_item['cityName'] = detail_address.get('district')
        house_item['districtName'] = detail_address.get('suburb')
        house_item['unitNumber'] = detail_address.get('unit-number')
        house_item['streetNumber'] = detail_address.get('street-number')
        house_item['streetName'] = detail_address.get('street')
        house_item['title'] = full_address if len(full_address) != 0 else house_attributes.get('header')
        house_item['englishDescription'] = house_attributes.get('description')
        house_item['landArea'] = house_attributes.get('land-area')
        house_item['landAreaUnit'] = house_attributes.get('land-area-unit')
        house_item['floorArea'] = house_attributes.get('floor-area')
        house_item['floorAreaUnit'] = house_attributes.get('floor-area-unit')
        house_item['bedrooms'] = house_attributes.get('bedroom-count')
        house_item['bathrooms'] = house_attributes.get('bathroom-count')        
        house_item['listing_no'] = house_attributes.get('listing-no')
        house_item['garageParking'] = house_attributes.get('parking-garage-count')
        house_item['offStreetParking'] = house_attributes.get('parking-covered-count') 
        house_item['hasSwimmingPool'] = house_attributes.get('has-swimming-pool')
        house_item['priceDisplay'] = house_attributes.get('price-display')
        house_item['priceCode'] = house_attributes.get('price-code')
        house_item['auctionTime'] = house_attributes.get('auction-time')
        house_item['auctionAddress'] = house_attributes.get('auction-location')
        house_item['tenderTime'] = house_attributes.get('tender-date')
        house_item['deadlineTime'] = house_attributes.get('deadline-date')
        house_item['otherFacilities'] = house_attributes.get('other-features')  
        house_item['videoSrc'] = house_attributes.get('videos')
        house_item['latitude'] = detail_address.get('latitude')
        house_item['longtitude'] = detail_address.get('longitude')
        house_item['address'] = full_address
        house_item['subtitle'] = house_attributes.get('header')
        # house_item['features'] = house_attributes.get('features')
        house_item['detail_address'] = detail_address
        house_item['slugRegion'] = detail_address.get('region-slug')
        house_item['listing_type'] = house_attributes.get('listing-type')
        house_item['region_fq_slug'] = detail_address.get('region-fq-slug')
        house_item['city_fq_slug'] = detail_address.get('district-fq-slug')
        house_item['district_fq_slug'] = detail_address.get('suburb-display-fq-slug')

        house_item['agency'] = relationships.get('offices')
        house_item['agents'] = relationships.get('agents')
        
        # if included_data is not None:
        #     agents = []
        #     for item in included_data:
        #         if item['type'] == 'agent':
        #             agents.append(item)
        #             if len(agents) == 1:
        #                 house_item['agent'] = item.get('attributes')
        #         else:
        #             house_item['agency'] = item.get('attributes')
        #     house_item['agents'] = agents

        house_item['pubished_date'] = house_attributes.get('published-date')

        photos = []
        for photo_item in house_attributes['photos']:
            photo_url = self.media_url + photo_item['base-url'] + '.jpg'
            photo = {"original_name": "", "url": photo_url}
            photos.append(photo)
        house_item['photos'] = photos

        floorPlanPhotos = []
        # logging.info(house_attributes.get('floorplans'))
        if len(house_attributes.get('floorplans')) != 0:
            for photo_item in house_attributes.get('floorplans'):
                photo = {"original_name": "", "url": photo_item.get('url')}
                floorPlanPhotos.append(photo)
        house_item['floorPlanPhotos'] = floorPlanPhotos


        propertyShortId = house_attributes.get('property-short-id')
        house_item['propertyShortId'] = propertyShortId

        if detail_address.get('geopoint') != "":
            schools = house_attributes.get('schools')
            if len(schools) != 0:
                schools_params = {
                    'filter[geocode]': f"{detail_address.get('longitude')},{detail_address.get('latitude')}",
                    'filter[includeNearby]': 'true',
                    'page[responseType]': 'no-geo',
                    'page[limit]': 50
                }
                schools_url = self.schools_base_url + parse.urlencode(schools_params)
                schools_request = Request(url=schools_url, headers=self.realestate_header)
                schools_deferred = self.crawler.engine.download(schools_request)
                schools_response = await maybe_deferred_to_future(schools_deferred)
                if schools_response is not None:
                    schools_json_data = json.loads(schools_response.text)
                    schools_data = schools_json_data['data']
                    primarySchool = []
                    intermediateSchool = []
                    secondarySchool = []
                    for school in schools_data:
                        school_attributes = school.get('attributes')
                        organization_type = school_attributes.get('organization-type')
                        school_data = {
                            'organization_name': school_attributes.get('organization-name'),
                            'coed_status': school_attributes.get('coed-status'),
                            'geo_radius': school_attributes.get('geo-radius'),
                            'in_zone': school_attributes.get('in-zone'),
                            'eqi': school_attributes.get('eqi'),
                            'organization_type': organization_type,
                            'address': school_attributes.get('address'),
                            'origin_attributes': school_attributes
                        }
                        if 'Primary' in organization_type:
                            primarySchool.append(school_data)
                        elif 'Intermediate' in organization_type:
                            intermediateSchool.append(school_data)
                        else:
                            secondarySchool.append(school_data)

                    house_item['primarySchool'] = primarySchool
                    house_item['intermediateSchool'] = intermediateSchool
                    house_item['secondarySchool'] = secondarySchool                  

            child_cares = house_attributes.get('child-cares')
            if child_cares is not None:
                child_cares_params = ''
                for child_care in child_cares:
                    child_cares_params += f"filter[ids][]={child_care.get('short-id')}&"

                child_cares_params += 'page[limit]=50'
                child_cares_params = child_cares_params.replace('[', '%5B').replace(']', '%5D')
                child_cares_url = self.childcares_base_url + child_cares_params
                child_cares_request = Request(url=child_cares_url, headers=self.realestate_header)
                child_cares_deferred = self.crawler.engine.download(child_cares_request)
                child_cares_response = await maybe_deferred_to_future(child_cares_deferred)
                child_cares_json_data = json.loads(child_cares_response.text)
                child_cares_data = child_cares_json_data['data']
                house_item['childCares'] = child_cares_data 
        

        if propertyShortId is not None:
            property_url = self.properties_base_url + propertyShortId
            property_request = Request(url=property_url, headers=self.realestate_header)
            property_deferred = self.crawler.engine.download(property_request)
            property_response = await maybe_deferred_to_future(property_deferred)
            property_json_data = json.loads(property_response.text)
            properties_data = property_json_data['data']
            if properties_data is not None:
                council_information = properties_data.get('attributes').get('council-information')
                if council_information is not None:
                    house_item['capitalValue'] = properties_data.get('attributes').get('council-information').get('capital-value')
                
                house_item['buildingAge'] = properties_data.get('building-age')            
        yield house_item
